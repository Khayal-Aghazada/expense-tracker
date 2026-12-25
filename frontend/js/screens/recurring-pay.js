import { api } from "../api.js";
import { categoryLabel, categoryOptions } from "../core/categories.js";
import { h } from "../core/escape.js";
import { iconButton } from "../core/icon-button.js";
import { dateInput, textArea } from "../core/field.js";
import { toApiAmount } from "../core/format.js";
import { t } from "../core/i18n.js";
import { openModal } from "../core/modal.js";
import { notifyError } from "../core/notify.js";
import { createSelect } from "../core/select.js";
import { categoriesFor, defaultCategory, viennaNow } from "../core/transactions.js";

const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const MAX_COMMENT_LENGTH = 1000;
const MINUTE_LENGTH = 16;
const EXPENSE = "EXPENSE";
const LAST_CARD_KEY = "recurring.pay_card";
const CONVERT_PATH = "/api/currency/convert";
const RECURRING_PATH = "/api/recurring";
const CARDS_PATH = "/api/cards";

function rememberedCard(cards) {
  const stored = Number(localStorage.getItem(LAST_CARD_KEY));
  return (cards.find((card) => card.id === stored) ?? cards[0])?.id ?? null;
}

function initialValues(bill, cards) {
  const category = categoriesFor(EXPENSE).includes(bill.category) ? bill.category : defaultCategory(EXPENSE);
  return { card_id: rememberedCard(cards), amount: Number(bill.amount).toFixed(2), occurred_at: viennaNow(), comments: "", category };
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
  if (values.comments.length > MAX_COMMENT_LENGTH) {
    errors.comments = t("common.at_most", { max: MAX_COMMENT_LENGTH });
  }
  return errors;
}

function toPayload(values) {
  const { card_id, amount, occurred_at, comments, category } = values;
  return {
    card_id,
    amount: toApiAmount(amount.replace(",", ".")),
    occurred_at: occurred_at.length === MINUTE_LENGTH ? `${occurred_at}:00` : occurred_at,
    comments: comments.trim() || null,
    category,
  };
}

export function openRecurringPay({ bill, cards, onSubmit }) {
  const values = initialValues(bill, cards);
  const amount = h("input", { class: "amount-input", type: "text", inputmode: "decimal", placeholder: "0.00", autocomplete: "off", value: values.amount });
  amount.addEventListener("input", () => {
    values.amount = amount.value;
  });

  async function prefill(cardId) {
    const target = cards.find((card) => card.id === cardId);
    if (!target) {
      return;
    }
    try {
      const converted = target.currency === bill.currency ? { amount: bill.amount } : await api.get(`${CONVERT_PATH}?amount=${bill.amount}&from=${bill.currency}&to=${target.currency}`);
      if (values.card_id === cardId) {
        values.amount = Number(converted.amount).toFixed(2);
        amount.value = values.amount;
      }
    } catch (error) {
      notifyError(error);
    }
  }

  const card = createSelect({
    items: cards.map(({ id, label, currency }) => ({ value: id, text: `${label} (${currency})` })),
    value: values.card_id,
    placeholder: t("transaction.select_card"),
    searchable: true,
    onChange: (value) => {
      values.card_id = value;
      prefill(value);
    },
  });
  const category = createSelect({
    items: categoryOptions(categoriesFor(EXPENSE)),
    value: values.category,
    searchable: true,
    renderOption: ({ value }) => categoryLabel(value),
    onChange: (value) => {
      values.category = value;
    },
  });

  prefill(values.card_id);
  openModal({
    title: t("recurring.pay_with_transaction"),
    focus: amount,
    widgets: [card, category],
    validate: () => validate(values, cards),
    submit: async () => {
      await onSubmit(toPayload(values));
      localStorage.setItem(LAST_CARD_KEY, String(values.card_id));
    },
    fields: [
      { name: "card_id", label: t("overview.card"), control: card.node },
      { name: "amount", label: t("overview.amount"), control: amount },
      { name: "occurred_at", label: t("transaction.date_time"), control: dateInput(values, "occurred_at", { type: "datetime-local" }) },
      { name: "category", label: t("overview.category"), control: category.node },
      { name: "comments", label: t("common.comment"), control: textArea(values, "comments", { maxlength: MAX_COMMENT_LENGTH }) },
    ],
  });
}

export function billPayActions(bill, { onPaid, onTransaction }) {
  async function markPaid() {
    try {
      const [main] = await api.get(CARDS_PATH);
      if (main) {
        await api.post(`${RECURRING_PATH}/${bill.id}/pay-with-transaction`, { card_id: main.id });
        await onTransaction();
        return;
      }
      await api.post(`${RECURRING_PATH}/${bill.id}/pay`);
      await onPaid();
    } catch (error) {
      notifyError(error);
    }
  }

  async function openPay() {
    try {
      const cards = await api.get(CARDS_PATH);
      openRecurringPay({
        bill,
        cards,
        onSubmit: async (payload) => {
          await api.post(`${RECURRING_PATH}/${bill.id}/pay-with-transaction`, payload);
          await onTransaction();
        },
      });
    } catch (error) {
      notifyError(error);
    }
  }

  return h("span", { class: "split-btn" }, iconButton("check", t("recurring.mark_paid"), markPaid), iconButton("chevron", t("recurring.pay_with_transaction"), openPay));
}
