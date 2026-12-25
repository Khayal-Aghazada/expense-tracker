import { categoryName } from "./categories.js";
import { formatDay, formatMajor } from "./format.js";
import { t, tn } from "./i18n.js";

const SEVERITY_ICONS = { info: "info", warning: "alert", danger: "danger" };
const MONEY = (value) => formatMajor(Number(value));
const DEBT_DIRECTIONS = { I_OWE: "notif.debt_overdue.i_owe", OWED_TO_ME: "notif.debt_overdue.owed_to_me" };
const TARGETS = {
  bill: { hash: "#/overview", block: "recurring" },
  budget: { hash: "#/overview", block: "budgets" },
  debt: { hash: "#/debts", block: null },
  goal: { hash: "#/future-spendings", block: null },
};

const SENTENCES = {
  bill_upcoming: (p) => tn("notif.bill_upcoming", p.days, { title: p.title, amount: MONEY(p.amount), currency: p.currency }),
  bill_due: (p) => t("notif.bill_due", { title: p.title, amount: MONEY(p.amount), currency: p.currency }),
  bill_overdue: (p) => tn("notif.bill_overdue", p.days, { title: p.title, amount: MONEY(p.amount), currency: p.currency }),
  debt_overdue: (p) => tn(DEBT_DIRECTIONS[p.direction], p.days, { person: p.person, amount: MONEY(p.amount), currency: p.currency, date: formatDay(p.due_on) }),
  budget_warning: (p) => t("notif.budget_warning", { period: t(`budget.period.${p.period}`), category: categoryName(p.category), percent: p.percent, spent: MONEY(p.spent), limit: MONEY(p.limit), currency: p.currency }),
  budget_exceeded: (p) => t("notif.budget_exceeded", { period: t(`budget.period.${p.period}`), category: categoryName(p.category), percent: p.percent, spent: MONEY(p.spent), limit: MONEY(p.limit), currency: p.currency }),
  goal_overdue: (p) => tn("notif.goal_overdue", p.days, { title: p.title, date: formatDay(p.target_date), remaining: MONEY(Math.max(Number(p.needed) - Number(p.have), 0)), currency: p.currency }),
};

export function notificationText(item) {
  return SENTENCES[item.kind](item.params);
}

export function notificationIcon(item) {
  return SEVERITY_ICONS[item.severity];
}

export function notificationTarget(item) {
  return { ...TARGETS[item.entity_type], entity: `${item.entity_type}:${item.entity_id}` };
}
