import { api } from "../api.js";
import { categoryLabel, categoryName, categoryOptions } from "../core/categories.js";
import { debounce } from "../core/debounce.js";
import { flagText } from "../core/flags.js";
import { createTagInput } from "../core/tag-input.js";
import { h } from "../core/escape.js";
import { formatMajor } from "../core/format.js";
import { t } from "../core/i18n.js";
import { dateInput, textArea } from "../core/field.js";
import { openModal } from "../core/modal.js";
import { segmented } from "../core/segmented.js";
import { createSelect } from "../core/select.js";
import { categoriesFor, defaultCategory, toPayload, transactionTypes, viennaNow } from "../core/transactions.js";

export const AMOUNT_PATTERN =/^\d{1,12}([.,]\d{1,2})?$/;
export const MAX_COMMENT_LENGTH =1000;
const DEFAULT_TYPE = "EXPENSE";
const BUDGET_STATUS_PATH = "/api/budgets/status";
const TAGS_PATH = "/api/tags";
const CHECK_PATH = "/api/transactions/check";
const CHECK_DELAY = 400;
const WARNING_PERCENT = 80;
const DAY_LENGTH = 10;

function initialValues(transaction, cards, date) {
  if (transaction) {
    return {
      occurred_at: transaction.occurred_at,
      amount: transaction.amount.toFixed(2),
      type: transaction.type,
      category: transaction.category,
      comments: transaction.comments ?? "",
      tags: transaction.tags ?? [],
      card_id: transaction.card_id,
      version: transaction.version,
    };
  }
  return {
    occurred_at: date ? `${date}${viennaNow().slice(DAY_LENGTH)}` : viennaNow(),
    amount: "",
    type: DEFAULT_TYPE,
    category: defaultCategory(DEFAULT_TYPE),
    comments: "",
    tags: [],
    card_id: cards[0]?.id ?? null,
  };
}

function validate(values, cards) {
  const errors = {};
  if (!AMOUNT_PATTERN.test(values.amount.trim()) || Number(values.amount.replace(",", ".")) <= 0) {
    errors.amount = t("common.error_amount_positive");
  }
  if (!values.occurred_at) {
    errors.occurred_at = t("transaction.error_date");
  }
  if (!cards.some((card) => card.id === values.card_id)) {
    errors.card_id = t("transaction.error_card");
  }
  if (!values.category) {
    errors.category = t("transaction.error_category");
  }
  if (values.comments.length > MAX_COMMENT_LENGTH) {
    errors.comments = t("common.at_most", { max: MAX_COMMENT_LENGTH });
  }
  return errors;
}

function budgetNote(budgets, values) {
  const matching = values.type === DEFAULT_TYPE ? budgets.filter((item) => item.category === values.category && item.percent >= WARNING_PERCENT) : [];
  const entry = matching.reduce((worst, item) => (worst === null || item.percent > worst.percent ? item : worst), null);
  if (!entry) {
    return null;
  }
  const remaining = Number(entry.remaining);
  const params = { period: t(`budget.period.${entry.period}`), category: categoryName(entry.category), percent: entry.percent, amount: formatMajor(Math.abs(remaining)), currency: entry.currency };
  return { text: t(remaining > 0 ? "budget.inline_warning" : "budget.inline_exceeded", params), exceeded: remaining <= 0 };
}

export function openTransactionForm({ transaction, cards, onSubmit, date = null }) {
  const values = initialValues(transaction, cards, date);
  const note = h("p", { class: "budget-note", role: "status", hidden: true });
  const flagNote = h("p", { class: "flag-note", role: "status", hidden: true });
  let budgets = [];
  let checkToken = 0;

  function showFlags(flags) {
    flagNote.hidden = flags.length === 0;
    flagNote.textContent = flags.map(flagText).join(" ");
  }

  async function runCheck() {
    const current = ++checkToken;
    if (values.type !== DEFAULT_TYPE || Object.keys(validate(values, cards)).length > 0) {
      showFlags([]);
      return;
    }
    const { version, ...body } = toPayload(values);
    try {
      const flags = await api.post(transaction ? `${CHECK_PATH}?exclude_id=${transaction.id}` : CHECK_PATH, body);
      if (current === checkToken) {
        showFlags(flags);
      }
    } catch {
      if (current === checkToken) {
        showFlags([]);
      }
    }
  }

  const scheduleCheck = debounce(runCheck, CHECK_DELAY);

  function refreshNote() {
    const found = budgetNote(budgets, values);
    note.hidden = !found;
    note.textContent = found?.text ?? "";
    note.classList.toggle("is-exceeded", Boolean(found?.exceeded));
  }

  const category = createSelect({
    items: categoryOptions(categoriesFor(values.type)),
    value: values.category,
    searchable: true,
    renderOption: ({ value }) => categoryLabel(value),
    onChange: (value) => {
      values.category = value;
      refreshNote();
      scheduleCheck();
    },
  });
  const type = segmented(transactionTypes(), values.type, (value) => {
    values.type = value;
    values.category = defaultCategory(value);
    category.setItems(categoryOptions(categoriesFor(value)), values.category);
    refreshNote();
    scheduleCheck();
  });
  const amount = h("input", { class: "amount-input", type: "text", inputmode: "decimal", placeholder: "0.00", autocomplete: "off", value: values.amount });
  amount.addEventListener("input", () => {
    values.amount = amount.value;
    scheduleCheck();
  });
  const card = createSelect({
    items: cards.map(({ id, label }) => ({ value: id, text: label })),
    value: values.card_id,
    placeholder: t("transaction.select_card"),
    searchable: true,
    onChange: (value) => {
      values.card_id = value;
      scheduleCheck();
    },
  });

  const tags = createTagInput({
    tags: values.tags,
    onChange: (next) => {
      values.tags = next;
    },
  });

  openModal({
    title: transaction ? t("transaction.edit") : t("transaction.add"),
    focus: amount,
    widgets: [category, card, tags],
    validate: () => validate(values, cards),
    submit: () => onSubmit(toPayload(values)),
    fields: [
      { node: type.node },
      { name: "amount", label: t("overview.amount"), control: amount },
      { node: flagNote },
      { name: "occurred_at", label: t("transaction.date_time"), control: dateInput(values, "occurred_at", { type: "datetime-local" }) },
      { name: "card_id", label: t("overview.card"), control: card.node },
      { name: "category", label: t("overview.category"), control: category.node },
      { node: note },
      { name: "tags", label: t("tags.label"), control: tags.node },
      { name: "comments", label: t("common.comment"), control: textArea(values, "comments", { maxlength: MAX_COMMENT_LENGTH }) },
    ],
  });
  api
    .get(BUDGET_STATUS_PATH)
    .then((status) => {
      budgets = status.items;
      refreshNote();
    })
    .catch(() => {});
  api
    .get(TAGS_PATH)
    .then((items) => tags.setSuggestions(items.map((item) => item.name)))
    .catch(() => {});
}
