import { api } from "../api.js";
import { confirmDialog } from "../core/dialog.js";
import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { categoryBadge } from "../core/categories.js";
import { formatDay, formatMajor } from "../core/format.js";
import { iconButton } from "../core/icon-button.js";
import { notifyError } from "../core/notify.js";
import { dragHandle } from "../core/sortable.js";
import { viennaNow } from "../core/transactions.js";
import { FREQUENCIES, openRecurringForm } from "./recurring-form.js";
import { billPayActions } from "./recurring-pay.js";

const RECURRING_PATH = "/api/recurring";
const DAY_LENGTH = 10;
const FREQUENCY_KEY = Object.fromEntries(FREQUENCIES.map(({ value, text }) => [value, text]));
const STATUS = {
  paid: { text: "recurring.paid", tone: "is-paid" },
  inactive: { text: "recurring.inactive", tone: "is-paid" },
  overdue: { text: "recurring.overdue", tone: "is-overdue" },
  today: { text: "recurring.today", tone: "is-today" },
  upcoming: { text: "recurring.upcoming", tone: "is-upcoming" },
};

function statusOf(bill, today) {
  if (bill.paid) {
    return STATUS.paid;
  }
  if (!bill.active) {
    return STATUS.inactive;
  }
  if (bill.next_occurrence < today) {
    return STATUS.overdue;
  }
  return bill.next_occurrence === today ? STATUS.today : STATUS.upcoming;
}

export function createRecurring(onChange, onTransactionChange) {
  const list = h("div", { class: "bill-list" }, h("p", { class: "bill-empty" }, t("common.loading")));
  const node = h(
    "article",
    { class: "card recurring", "data-id": "recurring" },
    h(
      "header",
      { class: "panel-head" },
      h("h3", { class: "card-title" }, t("metric.repetitive")),
      h("button", { class: "btn btn-ghost btn-small", type: "button", onClick: () => openForm(null) }, t("recurring.add")),
      dragHandle(),
    ),
    list,
  );

  async function refresh() {
    await Promise.all([load(), onChange()]);
  }

  async function perform(action) {
    try {
      await action();
      await refresh();
    } catch (error) {
      notifyError(error);
    }
  }

  async function remove(bill) {
    if (await confirmDialog(t("common.confirm_delete_item", { title: bill.title }), t("common.confirm_delete"))) {
      await perform(() => api.del(`${RECURRING_PATH}/${bill.id}`));
    }
  }

  function openForm(bill) {
    openRecurringForm({
      bill,
      onSubmit: async (payload) => {
        await (bill ? api.put(`${RECURRING_PATH}/${bill.id}`, payload) : api.post(RECURRING_PATH, payload));
        await refresh();
      },
    });
  }

  function payActions(bill) {
    return billPayActions(bill, { onPaid: refresh, onTransaction: () => Promise.all([load(), onTransactionChange()]) });
  }

  function billRow(bill, today) {
    const status = statusOf(bill, today);
    return h(
      "div",
      { class: `bill-row${bill.paid || !bill.active ? " is-muted" : ""}`, "data-entity": `bill:${bill.id}` },
      h("div", { class: "bill-title" }, categoryBadge(bill.category), h("span", { class: "cat-name" }, bill.title)),
      h("div", { class: "bill-amount" }, `${formatMajor(Number(bill.amount))} ${bill.currency}`),
      h("div", { class: "bill-meta" }, t(FREQUENCY_KEY[bill.frequency])),
      h("div", { class: "bill-meta" }, formatDay(bill.next_occurrence)),
      h("span", { class: `chip ${status.tone}` }, t(status.text)),
      h(
        "div",
        { class: "bill-actions" },
        bill.paid ? null : payActions(bill),
        iconButton("edit", t("common.edit"), () => openForm(bill)),
        iconButton("trash", t("common.delete"), () => remove(bill), "is-danger"),
      ),
    );
  }

  function emptyState() {
    return h("div", { class: "empty-state" }, h("p", {}, t("recurring.empty")), h("button", { class: "btn", type: "button", onClick: () => openForm(null) }, t("recurring.add")));
  }

  async function load() {
    node.classList.add("is-loading");
    try {
      const bills = await api.get(RECURRING_PATH);
      const today = viennaNow().slice(0, DAY_LENGTH);
      list.replaceChildren(...(bills.length > 0 ? bills.map((bill) => billRow(bill, today)) : [emptyState()]));
    } catch (error) {
      notifyError(error);
    } finally {
      node.classList.remove("is-loading");
    }
  }

  return { node, load };
}
