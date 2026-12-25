import { api } from "../api.js";
import { categoryBadge, categoryName } from "../core/categories.js";
import { confirmDialog } from "../core/dialog.js";
import { h } from "../core/escape.js";
import { formatMajor } from "../core/format.js";
import { t, tn } from "../core/i18n.js";
import { iconButton } from "../core/icon-button.js";
import { notifyError } from "../core/notify.js";
import { dragHandle } from "../core/sortable.js";
import { openBudgetForm } from "./budget-form.js";

const BUDGETS_PATH = "/api/budgets";
const STATUS_PATH = "/api/budgets/status";
const FULL_BAR = 100;
const PERIOD_ORDER = ["WEEKLY", "MONTHLY"];
const TONES = { ok: "", warning: "is-warning", exceeded: "is-exceeded" };

function money(value, currency) {
  return { amount: formatMajor(Math.abs(Number(value))), currency };
}

function budgetRow(entry, actions) {
  const remaining = Number(entry.remaining);
  const left = remaining >= 0 ? t("budget.remaining", money(remaining, entry.currency)) : t("budget.over", money(remaining, entry.currency));
  const fill = h("div", { class: "progress-fill" });
  fill.style.width = `${Math.min(entry.percent, FULL_BAR)}%`;
  return h(
    "div",
    { class: `budget-row ${TONES[entry.state]}`.trim(), "data-entity": `budget:${entry.id}` },
    h(
      "div",
      { class: "budget-head" },
      h("div", { class: "bill-title" }, categoryBadge(entry.category), h("span", { class: "cat-name" }, categoryName(entry.category)), h("span", { class: "chip" }, t(`budget.period.${entry.period}`))),
      h("div", { class: "budget-figures" }, t("budget.spent_of", { spent: formatMajor(Number(entry.spent)), limit: formatMajor(Number(entry.limit_amount)), currency: entry.currency })),
      h("strong", { class: "budget-percent" }, `${entry.percent}%`),
      h("div", { class: "bill-actions" }, ...actions),
    ),
    h("div", { class: "progress-bar" }, fill),
    h("div", { class: "budget-notes" }, h("span", {}, left), h("span", {}, tn("budget.days_left", entry.days_left))),
  );
}

export function createBudgets(onChange) {
  const list = h("div", { class: "budget-list" }, h("p", { class: "bill-empty" }, t("common.loading")));
  const addButton = h("button", { class: "btn btn-ghost btn-small", type: "button", onClick: () => openForm(null) }, t("budget.add"));
  const node = h(
    "article",
    { class: "card budgets", "data-id": "budgets" },
    h("header", { class: "panel-head" }, h("h3", { class: "card-title" }, t("budget.title")), addButton, dragHandle()),
    list,
  );
  let items = [];

  async function refresh() {
    await Promise.all([load(), onChange()]);
  }

  async function remove(entry) {
    if (!(await confirmDialog(t("common.confirm_delete_item", { title: categoryName(entry.category) }), t("common.confirm_delete")))) {
      return;
    }
    try {
      await api.del(`${BUDGETS_PATH}/${entry.id}`);
      await refresh();
    } catch (error) {
      notifyError(error);
    }
  }

  function openForm(entry) {
    openBudgetForm({
      budget: entry,
      takenBudgets: items,
      onSubmit: async (payload) => {
        await (entry ? api.put(`${BUDGETS_PATH}/${entry.id}`, { period: payload.period, limit_amount: payload.limit_amount, currency: payload.currency }) : api.post(BUDGETS_PATH, payload));
        await refresh();
      },
    });
  }

  function emptyState() {
    return h("div", { class: "empty-state" }, h("p", {}, t("budget.empty")), h("button", { class: "btn", type: "button", onClick: () => openForm(null) }, t("budget.add")));
  }

  function rowActions(entry) {
    return [iconButton("edit", t("common.edit"), () => openForm(entry)), iconButton("trash", t("common.delete"), () => remove(entry), "is-danger")];
  }

  function groups() {
    const present = PERIOD_ORDER.filter((period) => items.some((entry) => entry.period === period));
    return present.flatMap((period) => [
      ...(present.length > 1 ? [h("h4", { class: "budget-group" }, t(`budget.period.${period}`))] : []),
      ...items.filter((entry) => entry.period === period).map((entry) => budgetRow(entry, rowActions(entry))),
    ]);
  }

  async function load() {
    node.classList.add("is-loading");
    try {
      const status = await api.get(STATUS_PATH);
      items = status.items;
      addButton.hidden = items.length === 0;
      list.replaceChildren(...(items.length > 0 ? groups() : [emptyState()]));
    } catch (error) {
      notifyError(error);
    } finally {
      node.classList.remove("is-loading");
    }
  }

  return { node, load };
}
