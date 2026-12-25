import { categoryOptions } from "../core/categories.js";
import { localized, t } from "../core/i18n.js";
import { dateInput, selectInput, textArea, textInput, toggle } from "../core/field.js";
import { CURRENCIES, toApiAmount } from "../core/format.js";
import { openModal } from "../core/modal.js";
import { categoriesFor, viennaNow } from "../core/transactions.js";

const FALLBACK_CATEGORY = "Other";
const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const MAX_TITLE_LENGTH = 200;
const MAX_NOTE_LENGTH = 1000;
const DAY_LENGTH = 10;

export const FREQUENCIES = [
  { value: "weekly", text: "frequency.weekly" },
  { value: "monthly", text: "frequency.monthly" },
  { value: "yearly", text: "frequency.yearly" },
];

function initialValues(bill) {
  if (bill) {
    return {
      title: bill.title,
      amount: Number(bill.amount).toFixed(2),
      currency: bill.currency,
      frequency: bill.frequency,
      category: bill.category,
      next_occurrence: bill.next_occurrence,
      active: bill.active,
      note: bill.note ?? "",
    };
  }
  return { title: "", amount: "", currency: CURRENCIES[0], frequency: "monthly", category: FALLBACK_CATEGORY, next_occurrence: viennaNow().slice(0, DAY_LENGTH), active: true, note: "" };
}

function validate(values) {
  const errors = {};
  if (!values.title.trim() || values.title.length > MAX_TITLE_LENGTH) {
    errors.title = t("recurring.error_title", { max: MAX_TITLE_LENGTH });
  }
  if (!AMOUNT_PATTERN.test(values.amount.trim()) || Number(values.amount.replace(",", ".")) <= 0) {
    errors.amount = t("common.error_amount_positive");
  }
  if (!values.next_occurrence) {
    errors.next_occurrence = t("common.error_date");
  }
  if (values.note.length > MAX_NOTE_LENGTH) {
    errors.note = t("common.at_most", { max: MAX_NOTE_LENGTH });
  }
  return errors;
}

function toPayload(values) {
  return { ...values, title: values.title.trim(), amount: toApiAmount(values.amount.replace(",", ".")), note: values.note.trim() || null };
}

export function openRecurringForm({ bill, onSubmit }) {
  const values = initialValues(bill);
  const title = textInput(values, "title", { maxlength: MAX_TITLE_LENGTH });

  openModal({
    title: bill ? t("recurring.edit") : t("recurring.add"),
    focus: title,
    validate: () => validate(values),
    submit: () => onSubmit(toPayload(values)),
    fields: [
      { name: "title", label: t("goal.title"), control: title },
      { name: "amount", label: t("overview.amount"), control: textInput(values, "amount", { inputmode: "decimal", placeholder: "0.00" }) },
      { name: "currency", label: t("common.currency"), control: selectInput(values, "currency", CURRENCIES) },
      { name: "frequency", label: t("recurring.frequency"), control: selectInput(values, "frequency", localized(FREQUENCIES)) },
      { name: "category", label: t("overview.category"), control: selectInput(values, "category", categoryOptions(categoriesFor("EXPENSE"))) },
      { name: "next_occurrence", label: t("recurring.next"), control: dateInput(values, "next_occurrence") },
      { name: "active", label: t("recurring.active"), control: toggle(values, "active") },
      { name: "note", label: t("recurring.note"), control: textArea(values, "note", { maxlength: MAX_NOTE_LENGTH }) },
    ],
  });
}
