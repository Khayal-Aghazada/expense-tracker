import { toApiAmount, toMajor } from "./format.js";
import { t } from "./i18n.js";
import { state } from "./state.js";

export const VIENNA = "Europe/Vienna";
const WALL_CLOCK_LENGTH = 19;
const MINUTE_LENGTH = 16;

export const TYPE_KEYS = { INCOME: "type.income", EXPENSE: "type.expense" };
const PREFERRED_CATEGORY = { INCOME: "Salary", EXPENSE: "Groceries" };
const FALLBACK_CATEGORY = "Other";

export function transactionTypes() {
  return Object.entries(TYPE_KEYS).map(([value, key]) => ({ value, text: t(key) }));
}

export function categoriesFor(type) {
  const rows = type ? state.categories.filter((item) => item.type === type) : state.categories;
  return [...new Set(rows.map((item) => item.name))];
}

export function defaultCategory(type) {
  return categoriesFor(type).includes(PREFERRED_CATEGORY[type]) ? PREFERRED_CATEGORY[type] : FALLBACK_CATEGORY;
}

export function viennaNow() {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat("en-CA", {
      timeZone: VIENNA,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(new Date())
      .map((part) => [part.type, part.value]),
  );
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}:${parts.second}`;
}

export function toRow(transaction) {
  return { ...transaction, amount: toMajor(transaction.amount), occurred_at: transaction.occurred_at.slice(0, WALL_CLOCK_LENGTH) };
}

export function toPayload(values) {
  const { occurred_at, amount, type, category, comments, card_id, version, tags } = values;
  return { occurred_at: occurred_at.length === MINUTE_LENGTH ? `${occurred_at}:00` : occurred_at, amount: toApiAmount(amount.replace(",", ".")), type, category, comments: comments.trim() || null, card_id, tags: tags ?? [], version };
}
