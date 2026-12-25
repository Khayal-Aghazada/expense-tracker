import { api } from "../api.js";
import { setActions } from "../core/actions.js";
import { categoryLabel, categoryName } from "../core/categories.js";
import { confirmDialog } from "../core/dialog.js";
import { debounce } from "../core/debounce.js";
import { download } from "../core/download.js";
import { h, mount } from "../core/escape.js";
import { flagMarker } from "../core/flags.js";
import { t, tn } from "../core/i18n.js";
import { formatMajor, formatWallClock } from "../core/format.js";
import { iconButton } from "../core/icon-button.js";
import { icon } from "../core/icons.js";
import { notifyError, notifyUndo } from "../core/notify.js";
import { periodRange } from "../core/period.js";
import { createTable } from "../core/table.js";
import { toRow } from "../core/transactions.js";
import { TRANSFER_TYPE, isTransferRow, splitRowIds, toTransferRow } from "../core/transfers.js";
import { screenView } from "../core/view-state.js";
import { createBudgets } from "./budgets.js";
import { createDashboard } from "./dashboard.js";
import { createRecurring } from "./recurring.js";
import { tagChips } from "../core/tag-input.js";
import { setupButton } from "./onboarding.js";
import { openTransactionForm } from "./transaction-form.js";
import { openTransferForm } from "./transfer-form.js";

const TRANSACTIONS_PATH = "/api/transactions";
const TRANSFERS_PATH = "/api/transfers";
const TRANSFER_FILTER_KEYS = ["search", "card_id", "date_from", "date_to"];
const CARDS_PATH = "/api/cards";
const EXPORT_PATH = "/api/data/export";
const IMPORT_PATH = "/api/data/import";
const PAGE_SIZE = 100;
const SEARCH_DELAY = 250;
const MINOR_FACTOR = 100;

function currentFilters(view) {
  const { period, search, type, category, card_id, tags, tag_mode, flagged_only, hide_transfers } = view.get();
  return { search, type, category, card_id, tags, tag_mode: tags ? tag_mode : null, flagged_only, hide_transfers, ...periodRange(period) };
}

function toQuery(filters, extra = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries({ ...filters, ...extra })) {
    if (value !== null && value !== undefined && value !== "") {
      params.set(key, value);
    }
  }
  return params;
}

async function fetchAll(path, filters, convert) {
  const rows = [];
  for (let offset = 0; ; offset += PAGE_SIZE) {
    const page = await api.get(`${path}?${toQuery(filters, { offset, limit: PAGE_SIZE })}`);
    rows.push(...page.map(convert));
    if (page.length < PAGE_SIZE) {
      return rows;
    }
  }
}

async function fetchTransactions(filters) {
  return filters.type === TRANSFER_TYPE ? [] : fetchAll(TRANSACTIONS_PATH, withoutLocal(filters), toRow);
}

async function fetchTransfers(filters) {
  if (filters.hide_transfers || (filters.type && filters.type !== TRANSFER_TYPE) || filters.category || filters.tags || filters.flagged_only) {
    return [];
  }
  return fetchAll(TRANSFERS_PATH, Object.fromEntries(TRANSFER_FILTER_KEYS.map((key) => [key, filters[key]])), toTransferRow);
}

function withoutLocal({ hide_transfers, ...filters }) {
  return filters;
}

function exportFilters(filters) {
  const remote = withoutLocal(filters);
  return remote.type === TRANSFER_TYPE ? { ...remote, type: null } : remote;
}

function transferAmount(row) {
  const sent = `${formatMajor(row.amount_out)} ${row.from_currency}`;
  return row.from_currency === row.to_currency ? sent : `${sent} → ${formatMajor(row.amount_in)} ${row.to_currency}`;
}

function cardName(label, deleted) {
  return h("span", { class: deleted ? "is-deleted" : "" }, label);
}

function signed(minor) {
  return `${minor < 0 ? "-" : "+"}${formatMajor(Math.abs(minor) / MINOR_FACTOR)}`;
}

function totalsByCurrency(rows) {
  const totals = new Map();
  for (const row of rows) {
    const total = totals.get(row.currency) ?? { income: 0, expense: 0 };
    total[row.type === "INCOME" ? "income" : "expense"] += Math.round(row.amount * MINOR_FACTOR);
    totals.set(row.currency, total);
  }
  return totals;
}

function stat(label, text, tone) {
  return h("span", { class: "totals-stat" }, h("span", { class: "totals-caption" }, label), h("strong", { class: tone }, text));
}

function renderTotals(node, rows) {
  const groups = [...totalsByCurrency(rows)].map(([currency, { income, expense }]) => {
    const net = income - expense;
    return h(
      "div",
      { class: "totals-group" },
      h("span", { class: "totals-currency" }, currency),
      stat(t("type.income"), signed(income), "is-income"),
      stat(t("type.expense"), signed(-expense), "is-expense"),
      stat(t("metric.net"), signed(net), net < 0 ? "is-expense" : "is-income"),
    );
  });
  node.replaceChildren(...(groups.length > 0 ? groups : [h("span", {}, t("overview.no_transactions"))]));
}

async function importFile(file) {
  const report = await api.upload(`${IMPORT_PATH}/preview`, file);
  const message = t("import.confirm", { new: report.new, duplicate: report.duplicate, invalid: report.invalid });
  if (!(await confirmDialog(message, t("import.title")))) {
    return false;
  }
  await api.upload(IMPORT_PATH, file);
  return true;
}

export function render(container) {
  const view = screenView("overview");
  const recurring = createRecurring(() => dashboard.load(dashboardQuery(), true), () => reload(true));
  const budgets = createBudgets(() => dashboard.load(dashboardQuery(), true));
  const dashboard = createDashboard([recurring.node, budgets.node], { onFlagged: () => view.set({ flagged_only: true }) });
  const totals = h("div", { class: "totals" });
  const selectedCount = h("strong");
  let loadToken = 0;

  const refresh = debounce(reload, SEARCH_DELAY);

  function dashboardQuery() {
    const { date_from, date_to } = currentFilters(view);
    return toQuery({ date_from, date_to }).toString();
  }

  async function loadRows() {
    const current = ++loadToken;
    const filters = currentFilters(view);
    try {
      const [transactions, transfers] = await Promise.all([fetchTransactions(filters), fetchTransfers(filters)]);
      if (current === loadToken) {
        renderTotals(totals, transactions);
        table.setRows([...transactions, ...transfers]);
      }
    } catch (error) {
      notifyError(error);
    }
  }

  async function reload(force = false) {
    table.clearSelection();
    await Promise.all([loadRows(), dashboard.load(dashboardQuery(), force === true), budgets.load()]);
  }

  function changed() {
    table.firstPage();
    refresh();
  }

  async function openForm(transaction) {
    try {
      const cards = await api.get(CARDS_PATH);
      openTransactionForm({
        transaction,
        cards,
        onSubmit: async (payload) => {
          await (transaction ? api.put(`${TRANSACTIONS_PATH}/${transaction.id}`, payload) : api.post(TRANSACTIONS_PATH, payload));
          await reload(true);
        },
      });
    } catch (error) {
      notifyError(error);
    }
  }

  async function openTransfer(row) {
    try {
      const cards = await api.get(CARDS_PATH);
      openTransferForm({
        transfer: row,
        cards,
        onSubmit: async (payload) => {
          await (row ? api.put(`${TRANSFERS_PATH}/${row.transfer_id}`, payload) : api.post(TRANSFERS_PATH, payload));
          await reload(true);
        },
      });
    } catch (error) {
      notifyError(error);
    }
  }

  function openRow(row) {
    return isTransferRow(row) ? openTransfer(row) : openForm(row);
  }

  async function dismissFlags(id) {
    try {
      await api.post(`${TRANSACTIONS_PATH}/${id}/dismiss-flags`);
      await reload(true);
    } catch (error) {
      notifyError(error);
    }
  }

  async function deleteIds(ids) {
    if (!(await confirmDialog(tn("overview.confirm_delete", ids.length), t("common.confirm_delete")))) {
      return;
    }
    const { transferIds, transactionIds } = splitRowIds(ids);
    try {
      await Promise.all(transferIds.map((id) => api.del(`${TRANSFERS_PATH}/${id}`)));
      const removed = transactionIds.length > 0 ? await api.post(`${TRANSACTIONS_PATH}/bulk-delete`, { ids: transactionIds }) : null;
      await reload(true);
      if (removed) {
        notifyUndo(tn("overview.deleted", transactionIds.length), removed.undo_seconds, async () => {
          await api.post(`${TRANSACTIONS_PATH}/bulk-undo`, { ids: transactionIds });
          await reload(true);
        });
      }
    } catch (error) {
      notifyError(error);
    }
  }

  const bulkBar = h("div", { class: "bulk-bar", hidden: true }, selectedCount, h("button", { class: "btn btn-danger", type: "button", onClick: () => deleteIds(table.selectedIds()) }, t("overview.delete_selected")));
  const table = createTable({
    className: "transactions-grid",
    selectable: true,
    rowClass: (row) => (isTransferRow(row) ? "is-transfer" : ""),
    sort: { key: "occurred_at", direction: "descending" },
    onRowClick: openRow,
    onSelectionChange: (ids) => {
      selectedCount.textContent = t("overview.selected", { count: ids.length });
      bulkBar.hidden = ids.length === 0;
    },
    empty: () => h("div", { class: "empty-state" }, h("p", {}, t("overview.not_found")), h("button", { class: "btn", type: "button", onClick: () => openForm(null) }, t("transaction.add")), setupButton()),
    columns: [
      { key: "occurred_at", caption: t("overview.date"), render: (row) => formatWallClock(row.occurred_at) },
      {
        key: "category",
        caption: t("overview.category"),
        value: (row) => (isTransferRow(row) ? t("type.transfer") : categoryName(row.category)),
        render: (row) => (isTransferRow(row) ? h("span", { class: "transfer-label" }, icon("swap"), t("type.transfer")) : categoryLabel(row.category)),
      },
      { key: "comments", caption: t("common.comment"), render: (row) => h("div", { class: "comment-cell" }, row.comments ?? "", tagChips(row.tags)) },
      {
        key: "card_label",
        caption: t("overview.card"),
        render: (row) => (isTransferRow(row) ? h("span", {}, cardName(row.from_card_label, row.from_card_deleted), " → ", cardName(row.to_card_label, row.to_card_deleted)) : cardName(row.card_label, row.card_deleted)),
      },
      {
        key: "amount",
        caption: t("overview.amount"),
        align: "right",
        render: (row) => {
          if (isTransferRow(row)) {
            return h("span", { class: "is-neutral" }, transferAmount(row));
          }
          const income = row.type === "INCOME";
          const amount = h("span", { class: income ? "is-income" : "is-expense" }, `${income ? "+" : "-"}${formatMajor(row.amount)} ${row.currency}`);
          return row.flags?.length > 0 ? h("span", { class: "amount-flagged" }, flagMarker(row.flags), amount) : amount;
        },
      },
      {
        caption: "",
        align: "right",
        render: (row) =>
          h(
            "div",
            { class: "row-actions" },
            row.flags?.length > 0 ? iconButton("check", t("alerts.dismiss"), () => dismissFlags(row.id)) : null,
            iconButton("edit", t("common.edit"), () => openRow(row)),
            iconButton("trash", t("common.delete"), () => deleteIds([row.id]), "is-danger"),
          ),
      },
    ],
  });

  const fileInput = h("input", { type: "file", accept: ".txt,text/plain", hidden: true });
  fileInput.addEventListener("change", async () => {
    const [file] = fileInput.files;
    fileInput.value = "";
    if (!file) {
      return;
    }
    try {
      if (await importFile(file)) {
        await reload(true);
      }
    } catch (error) {
      notifyError(error);
    }
  });

  mount(container, dashboard.node, h("section", { class: "card table-card" }, bulkBar, table.node, totals, fileInput));
  setActions({
    primary: { label: t("transaction.add"), icon: "plus", onClick: () => openForm(null) },
    secondary: [
      { label: t("topbar.add_transfer"), icon: "swap", onClick: () => openTransfer(null) },
      { label: t("overview.import"), icon: "import", onClick: () => fileInput.click() },
      { label: t("topbar.export_excel"), icon: "export", onClick: () => download(`${EXPORT_PATH}?${toQuery(exportFilters(currentFilters(view)), { format: "xlsx" })}`) },
    ],
  });
  const unsubscribe = view.subscribe(changed);
  dashboard.load(dashboardQuery());
  recurring.load();
  budgets.load();
  loadRows();

  return () => {
    unsubscribe();
    dashboard.dispose();
  };
}
