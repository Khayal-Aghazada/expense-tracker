import { t } from "../core/i18n.js";
import { dateInput, selectInput, textArea, textInput } from "../core/field.js";
import { CURRENCIES, toApiAmount } from "../core/format.js";
import { openModal } from "../core/modal.js";
import { state } from "../core/state.js";
import { viennaNow } from "../core/transactions.js";

const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const MAX_TITLE_LENGTH = 200;
const MAX_COMMENT_LENGTH = 1000;
const DAY_LENGTH = 10;

function initialValues(goal) {
  if (goal) {
    return {
      title: goal.title,
      needed: Number(goal.needed).toFixed(2),
      have: Number(goal.have).toFixed(2),
      currency: goal.currency,
      target_date: goal.target_date,
      comments: goal.comments ?? "",
    };
  }
  return { title: "", needed: "", have: "0.00", currency: state.user.preferred_currency, target_date: viennaNow().slice(0, DAY_LENGTH), comments: "" };
}

function validate(values) {
  const errors = {};
  if (!values.title.trim() || values.title.length > MAX_TITLE_LENGTH) {
    errors.title = t("goal.error_title", { max: MAX_TITLE_LENGTH });
  }
  if (!AMOUNT_PATTERN.test(values.needed.trim()) || Number(values.needed.replace(",", ".")) <= 0) {
    errors.needed = t("common.error_amount_positive");
  }
  if (!AMOUNT_PATTERN.test(values.have.trim())) {
    errors.have = t("goal.error_have");
  }
  if (!values.target_date) {
    errors.target_date = t("common.error_date");
  }
  if (values.comments.length > MAX_COMMENT_LENGTH) {
    errors.comments = t("common.at_most", { max: MAX_COMMENT_LENGTH });
  }
  return errors;
}

function toPayload(values) {
  return {
    title: values.title.trim(),
    needed: toApiAmount(values.needed.replace(",", ".")),
    have: toApiAmount(values.have.replace(",", ".")),
    currency: values.currency,
    target_date: values.target_date,
    comments: values.comments.trim() || null,
  };
}

export function openGoalForm({ goal, onSubmit }) {
  const values = initialValues(goal);
  const title = textInput(values, "title", { maxlength: MAX_TITLE_LENGTH });

  openModal({
    title: goal ? t("goal.edit") : t("goal.add"),
    focus: title,
    validate: () => validate(values),
    submit: () => onSubmit(toPayload(values)),
    fields: [
      { name: "title", label: t("goal.title"), control: title },
      { name: "currency", label: t("common.currency"), control: selectInput(values, "currency", CURRENCIES) },
      { name: "needed", label: t("goal.needed"), control: textInput(values, "needed", { inputmode: "decimal", placeholder: "0.00" }) },
      { name: "have", label: t("goal.have"), control: textInput(values, "have", { inputmode: "decimal", placeholder: "0.00" }) },
      { name: "target_date", label: t("goal.target_date"), control: dateInput(values, "target_date") },
      { name: "comments", label: t("common.comment"), control: textArea(values, "comments", { maxlength: MAX_COMMENT_LENGTH }) },
    ],
  });
}
