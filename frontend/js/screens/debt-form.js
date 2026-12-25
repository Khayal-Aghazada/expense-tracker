import { t } from "../core/i18n.js";
import { dateInput, selectInput, textArea, textInput } from "../core/field.js";
import { CURRENCIES, formatMajor, toApiAmount } from "../core/format.js";
import { openModal } from "../core/modal.js";
import { state } from "../core/state.js";
import { viennaNow } from "../core/transactions.js";

const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const MAX_PERSON_LENGTH = 60;
const MAX_NOTE_LENGTH = 1000;
const DAY_LENGTH = 10;

export function directionItems() {
  return [
    { value: "OWED_TO_ME", text: t("debts.owed_to_me") },
    { value: "I_OWE", text: t("debts.i_owe") },
  ];
}

function initialValues(debt) {
  if (debt) {
    return {
      person: debt.person,
      direction: debt.direction,
      amount: Number(debt.amount).toFixed(2),
      currency: debt.currency,
      started_on: debt.started_on,
      due_on: debt.due_on ?? "",
      note: debt.note ?? "",
    };
  }
  return { person: "", direction: "OWED_TO_ME", amount: "", currency: state.user.preferred_currency, started_on: viennaNow().slice(0, DAY_LENGTH), due_on: "", note: "" };
}

function validate(values, debt) {
  const errors = {};
  const person = values.person.trim();
  if (!person || person.length > MAX_PERSON_LENGTH) {
    errors.person = t("debts.error_person", { max: MAX_PERSON_LENGTH });
  }
  const amount = Number(values.amount.replace(",", "."));
  if (!AMOUNT_PATTERN.test(values.amount.trim()) || amount <= 0) {
    errors.amount = t("common.error_amount_positive");
  } else if (debt && amount < Number(debt.paid)) {
    errors.amount = t("debts.error_below_paid", { paid: formatMajor(Number(debt.paid)) });
  }
  if (!values.started_on) {
    errors.started_on = t("common.error_date");
  }
  if (values.due_on && values.started_on && values.due_on < values.started_on) {
    errors.due_on = t("debts.error_due");
  }
  if (values.note.length > MAX_NOTE_LENGTH) {
    errors.note = t("common.at_most", { max: MAX_NOTE_LENGTH });
  }
  return errors;
}

function toPayload(values) {
  return {
    person: values.person.trim(),
    direction: values.direction,
    amount: toApiAmount(values.amount.replace(",", ".")),
    currency: values.currency,
    started_on: values.started_on,
    due_on: values.due_on || null,
    note: values.note.trim() || null,
  };
}

export function openDebtForm({ debt, onSubmit }) {
  const values = initialValues(debt);
  const person = textInput(values, "person", { maxlength: MAX_PERSON_LENGTH });
  const currency = selectInput(values, "currency", CURRENCIES);
  currency.disabled = Boolean(debt && debt.repayments.length > 0);

  openModal({
    title: debt ? t("debts.edit") : t("debts.add"),
    focus: person,
    validate: () => validate(values, debt),
    submit: () => onSubmit(toPayload(values)),
    fields: [
      { name: "person", label: t("debts.person"), control: person },
      { name: "direction", label: t("debts.direction"), control: selectInput(values, "direction", directionItems()) },
      { name: "currency", label: t("common.currency"), control: currency },
      { name: "amount", label: t("debts.amount"), control: textInput(values, "amount", { inputmode: "decimal", placeholder: "0.00" }) },
      { name: "started_on", label: t("debts.started"), control: dateInput(values, "started_on") },
      { name: "due_on", label: t("debts.due"), control: dateInput(values, "due_on") },
      { name: "note", label: t("debts.note"), control: textArea(values, "note", { maxlength: MAX_NOTE_LENGTH }) },
    ],
  });
}
