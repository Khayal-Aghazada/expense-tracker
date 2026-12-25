import { h } from "../core/escape.js";
import { CURRENCIES } from "../core/format.js";
import { t } from "../core/i18n.js";
import { control } from "../core/field.js";
import { toApiAmount } from "../core/format.js";
import { openModal } from "../core/modal.js";

export const MAX_LABEL_LENGTH = 120;
const MAX_NUMBER_LENGTH = 19;
const NUMBER_PATTERN = /^\d{4,19}$/;
export const AMOUNT_PATTERN =/^-?\d{1,12}([.,]\d{1,2})?$/;

function digitsOf(input) {
  return input.value.replace(/\s/g, "");
}

function changedFields(card, payload) {
  const changes = {};
  if (payload.label !== card.label) {
    changes.label = payload.label;
  }
  if (Number(payload.amount) !== Number(card.amount)) {
    changes.amount = payload.amount;
  }
  if (payload.number) {
    changes.number = payload.number;
  }
  return changes;
}

export function openCardForm({ card, onSubmit }) {
  const label = control("input", { type: "text", maxlength: MAX_LABEL_LENGTH, value: card?.label ?? "" });
  const number = control("input", {
    type: "text",
    inputmode: "numeric",
    maxlength: MAX_NUMBER_LENGTH + 4,
    placeholder: card ? t("card.number_keep") : t("card.number_hint"),
  });
  const amount = control("input", { type: "text", inputmode: "decimal", placeholder: "0.00", value: card ? Number(card.amount).toFixed(2) : "0.00" });
  const currency = control(
    "select",
    { disabled: Boolean(card) },
    CURRENCIES.map((code) => h("option", { value: code, selected: code === (card?.currency ?? CURRENCIES[0]) }, code)),
  );

  function validate() {
    const errors = {};
    if (!label.value.trim() || label.value.length > MAX_LABEL_LENGTH) {
      errors.label = t("card.error_label", { max: MAX_LABEL_LENGTH });
    }
    if (digitsOf(number) && !NUMBER_PATTERN.test(digitsOf(number))) {
      errors.number = t("card.error_number");
    }
    if (!AMOUNT_PATTERN.test(amount.value.trim())) {
      errors.amount = t("card.error_amount");
    }
    return errors;
  }

  function toPayload() {
    const payload = { label: label.value.trim(), amount: toApiAmount(amount.value.trim().replace(",", ".")) };
    if (digitsOf(number)) {
      payload.number = digitsOf(number);
    }
    if (!card) {
      payload.currency = currency.value;
      return payload;
    }
    return changedFields(card, payload);
  }

  openModal({
    title: card ? t("card.edit") : t("card.add"),
    focus: label,
    widgets: [],
    validate,
    submit: async () => {
      const payload = toPayload();
      if (!card || Object.keys(payload).length > 0) {
        await onSubmit(payload);
      }
    },
    fields: [
      { name: "label", label: t("card.label"), control: label },
      { name: "number", label: t("card.number"), control: number },
      { name: "amount", label: t("card.balance"), control: amount },
      { name: "currency", label: t("common.currency"), control: currency },
    ],
  });
}
