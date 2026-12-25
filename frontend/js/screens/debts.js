import { setActions } from "../core/actions.js";
import { api } from "../api.js";
import { confirmDialog } from "../core/dialog.js";
import { h, mount } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { formatDay, formatMajor } from "../core/format.js";
import { iconButton } from "../core/icon-button.js";
import { notifyError } from "../core/notify.js";
import { progressBar } from "../core/progress.js";
import { segmented } from "../core/segmented.js";
import { openDebtDetail } from "./debt-detail.js";
import { openDebtForm } from "./debt-form.js";

const DEBTS_PATH = "/api/debts";
const CARDS_PATH = "/api/cards";
const PERCENT = 100;
const PLACEHOLDER = "—";
const FILTERS = {
  all: {},
  owed: { direction: "OWED_TO_ME" },
  owe: { direction: "I_OWE" },
  settled: { status: "settled" },
};

function money(value, currency) {
  return `${formatMajor(Number(value))} ${currency}`;
}

function summaryCard(label, tone) {
  const amount = h("div", { class: `metric-value ${tone}` }, PLACEHOLDER);
  return {
    node: h("article", { class: "card metric" }, h("div", { class: "card-title" }, label), amount),
    update: (total, currency) => amount.replaceChildren(formatMajor(Number(total)), h("span", { class: "metric-currency" }, currency)),
  };
}

function filterOptions() {
  return [
    { value: "all", text: t("common.all") },
    { value: "owed", text: t("debts.owed_to_me") },
    { value: "owe", text: t("debts.i_owe") },
    { value: "settled", text: t("debts.settled") },
  ];
}

function groupByPerson(debts) {
  const groups = new Map();
  for (const debt of debts) {
    const key = debt.person.toLowerCase();
    groups.set(key, [...(groups.get(key) ?? []), debt]);
  }
  return [...groups.values()];
}

export function render(container) {
  const totals = { owed: summaryCard(t("debts.they_owe_me"), "is-income"), owe: summaryCard(t("debts.i_owe"), "is-expense") };
  const list = h("div", { class: "debt-list" });
  const empty = h("div", { class: "card empty-state", hidden: true }, h("p", {}, t("debts.empty")), h("button", { class: "btn", type: "button", onClick: () => openForm(null) }, t("debts.add")));
  let filter = "all";
  let debts = [];

  function debtRow(debt) {
    const percent = Math.round((Number(debt.paid) / Number(debt.amount)) * PERCENT);
    const outgoing = debt.direction === "I_OWE";
    const row = h(
      "div",
      { class: `debt-row${debt.status === "settled" ? " is-settled" : ""}`, "data-entity": `debt:${debt.id}` },
      h("span", { class: `chip ${outgoing ? "is-overdue" : "is-income"}` }, outgoing ? t("debts.i_owe") : t("debts.owed_to_me")),
      h(
        "div",
        { class: "debt-main" },
        h("strong", { class: "num" }, t("debts.remaining_of", { remaining: formatMajor(Number(debt.remaining)), amount: formatMajor(Number(debt.amount)), currency: debt.currency })),
        progressBar(percent),
      ),
      h(
        "span",
        { class: `debt-due${debt.overdue ? " is-expense" : ""}` },
        debt.status === "settled" ? t("debts.settled") : debt.due_on ? t("debts.due_on", { date: formatDay(debt.due_on) }) : t("debts.no_due"),
        debt.overdue ? ` · ${t("debts.overdue")}` : "",
      ),
      h(
        "div",
        { class: "row-actions" },
        debt.status === "open" ? iconButton("plus", t("debts.add_repayment"), () => openDetail(debt, true)) : null,
        iconButton("edit", t("common.edit"), () => openForm(debt)),
        iconButton("trash", t("common.delete"), () => confirmRemove(debt), "is-danger"),
      ),
    );
    row.addEventListener("click", (event) => {
      if (!event.target.closest(".row-actions")) {
        openDetail(debt, false);
      }
    });
    return row;
  }

  function renderList() {
    list.replaceChildren(
      ...groupByPerson(debts).map((group) => h("section", { class: "card debt-group" }, h("h3", { class: "card-title" }, group[0].person), group.map(debtRow))),
    );
    list.hidden = debts.length === 0;
    empty.hidden = debts.length > 0;
  }

  async function load() {
    const query = new URLSearchParams(FILTERS[filter]).toString();
    try {
      const [loaded, summary] = await Promise.all([api.get(query ? `${DEBTS_PATH}?${query}` : DEBTS_PATH), api.get(`${DEBTS_PATH}/summary`)]);
      debts = loaded;
      totals.owed.update(summary.owed_to_me, summary.currency);
      totals.owe.update(summary.i_owe, summary.currency);
    } catch (error) {
      notifyError(error);
      return;
    }
    renderList();
  }

  function openForm(debt) {
    openDebtForm({
      debt,
      onSubmit: async (payload) => {
        await (debt ? api.put(`${DEBTS_PATH}/${debt.id}`, { ...payload, version: debt.version }) : api.post(DEBTS_PATH, payload));
        await load();
      },
    });
  }

  async function openDetail(debt, focusForm) {
    try {
      const cards = await api.get(CARDS_PATH);
      openDebtDetail({ debt, cards, onChange: load, focusForm });
    } catch (error) {
      notifyError(error);
    }
  }

  async function confirmRemove(debt) {
    if (!(await confirmDialog(t("common.confirm_delete_item", { title: debt.person }), t("common.confirm_delete")))) {
      return;
    }
    try {
      await api.del(`${DEBTS_PATH}/${debt.id}`);
      await load();
    } catch (error) {
      notifyError(error);
    }
  }

  const filters = segmented(filterOptions(), filter, (value) => {
    filter = value;
    load();
  });

  mount(container, h("div", { class: "debt-summary" }, Object.values(totals).map((card) => card.node)), h("div", { class: "debt-filter" }, filters.node), list, empty);
  setActions({ primary: { label: t("debts.add"), icon: "plus", onClick: () => openForm(null) } });
  load();
}
