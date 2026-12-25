import { api } from "../api.js";
import { confirmDialog } from "../core/dialog.js";
import { h } from "../core/escape.js";
import { checkbox, dateInput, field, textArea, textInput } from "../core/field.js";
import { formatDay, formatMajor, toApiAmount } from "../core/format.js";
import { t } from "../core/i18n.js";
import { iconButton } from "../core/icon-button.js";
import { notifyError } from "../core/notify.js";
import { progressBar } from "../core/progress.js";
import { createSelect } from "../core/select.js";
import { viennaNow } from "../core/transactions.js";

const DEBTS_PATH = "/api/debts";
const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const MAX_COMMENT_LENGTH = 1000;
const DAY_LENGTH = 10;
const PERCENT = 100;
const LAST_CARD_KEY = "debts.record_card";

function money(value, currency) {
  return `${formatMajor(Number(value))} ${currency}`;
}

function rememberedCard(cards) {
  const stored = Number(localStorage.getItem(LAST_CARD_KEY));
  return (cards.find((card) => card.id === stored) ?? cards[0])?.id ?? null;
}

function stat(label, value) {
  return h("div", { class: "totals-stat" }, h("span", { class: "totals-caption" }, label), h("strong", {}, value));
}

function validate(values, debt, cards) {
  const errors = {};
  const amount = Number(values.amount.replace(",", "."));
  if (!AMOUNT_PATTERN.test(values.amount.trim()) || amount <= 0) {
    errors.amount = t("common.error_amount_positive");
  } else if (amount > Number(debt.remaining)) {
    errors.amount = t("debts.error_over", { remaining: money(debt.remaining, debt.currency) });
  }
  if (!values.repaid_on) {
    errors.repaid_on = t("common.error_date");
  }
  if (values.comment.length > MAX_COMMENT_LENGTH) {
    errors.comment = t("common.at_most", { max: MAX_COMMENT_LENGTH });
  }
  if (values.record && !cards.some((card) => card.id === values.card_id)) {
    errors.card_id = t("transaction.error_card");
  }
  return errors;
}

function toPayload(values) {
  return {
    amount: toApiAmount(values.amount.replace(",", ".")),
    repaid_on: values.repaid_on,
    comment: values.comment.trim() || null,
    record_transaction: values.record,
    card_id: values.record ? values.card_id : null,
  };
}

export function openDebtDetail({ debt: initial, cards, onChange, focusForm = false }) {
  let debt = initial;
  let widgets = [];
  let values = null;
  const content = h("div", { class: "debt-detail-body" });
  const close = h("button", { class: "btn btn-ghost", type: "button", onClick: dispose }, t("debts.close"));
  const backdrop = h("div", { class: "modal-backdrop" }, h("div", { class: "modal debt-detail", role: "dialog", "aria-modal": "true" }, content, h("div", { class: "modal-actions" }, close)));

  function resetValues() {
    values = { amount: Number(debt.remaining).toFixed(2), repaid_on: viennaNow().slice(0, DAY_LENGTH), comment: "", record: false, card_id: rememberedCard(cards) };
  }

  function repaymentRow(repayment) {
    return h(
      "li",
      { class: "debt-repayment" },
      h("span", { class: "debt-repayment-date" }, formatDay(repayment.repaid_on)),
      h("strong", { class: "num" }, money(repayment.amount, debt.currency)),
      h("span", { class: "debt-repayment-comment" }, repayment.comment ?? "", repayment.transaction_id ? h("span", { class: "chip is-paid" }, t("debts.linked")) : null),
      iconButton("trash", t("common.delete"), () => removeRepayment(repayment), "is-danger"),
    );
  }

  async function removeRepayment(repayment) {
    if (!(await confirmDialog(t("debts.confirm_delete_repayment"), t("common.confirm_delete")))) {
      return;
    }
    try {
      debt = await api.del(`${DEBTS_PATH}/${debt.id}/repayments/${repayment.id}`);
      await onChange();
      render();
    } catch (error) {
      notifyError(error);
    }
  }

  function repaymentForm() {
    const message = h("p", { class: "form-message" });
    const amount = field(t("debts.repayment_amount"), textInput(values, "amount", { inputmode: "decimal", placeholder: "0.00" }));
    const date = field(t("debts.repayment_date"), dateInput(values, "repaid_on"));
    const comment = field(t("common.comment"), textArea(values, "comment", { maxlength: MAX_COMMENT_LENGTH }));
    const card = createSelect({
      items: cards.map(({ id, label, currency }) => ({ value: id, text: `${label} (${currency})` })),
      value: values.card_id,
      placeholder: t("transaction.select_card"),
      searchable: true,
      onChange: (value) => {
        values.card_id = value;
      },
    });
    widgets.push(card);
    const cardField = field(t("overview.card"), card.node);
    cardField.node.hidden = !values.record;
    const record = h("label", { class: "debt-record" }, checkbox({ label: t("debts.record_transaction"), checked: values.record, onChange: (checked) => {
      values.record = checked;
      cardField.node.hidden = !checked;
    } }), h("span", {}, t("debts.record_transaction")));
    const submit = h("button", { class: "btn", type: "submit" }, t("debts.add_repayment"));
    const form = h("form", { class: "debt-repay-form", novalidate: true }, amount.node, date.node, comment.node, record, cardField.node, message, submit);
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const errors = validate(values, debt, cards);
      amount.setError(errors.amount);
      date.setError(errors.repaid_on);
      comment.setError(errors.comment);
      cardField.setError(errors.card_id);
      if (Object.keys(errors).length > 0) {
        return;
      }
      submit.disabled = true;
      message.textContent = "";
      try {
        debt = await api.post(`${DEBTS_PATH}/${debt.id}/repayments`, toPayload(values));
        if (values.record) {
          localStorage.setItem(LAST_CARD_KEY, String(values.card_id));
        }
        await onChange();
        resetValues();
        render();
      } catch (error) {
        message.textContent = error.message;
        submit.disabled = false;
      }
    });
    return { node: form, focus: () => form.querySelector("input")?.focus() };
  }

  function render() {
    widgets.forEach((widget) => widget.dispose());
    widgets = [];
    const original = Number(debt.amount);
    const percent = original > 0 ? Math.round((Number(debt.paid) / original) * PERCENT) : 0;
    const form = debt.status === "open" ? repaymentForm() : null;
    const dueClass = debt.overdue ? "debt-due is-expense" : "debt-due";
    const sections = [
      h(
        "header",
        { class: "debt-detail-head" },
        h("h2", { class: "card-title" }, debt.person),
        h("span", { class: `chip ${debt.direction === "OWED_TO_ME" ? "is-income" : "is-overdue"}` }, debt.direction === "OWED_TO_ME" ? t("debts.owed_to_me") : t("debts.i_owe")),
        debt.status === "settled" ? h("span", { class: "chip is-paid" }, t("debts.settled")) : null,
      ),
      h("div", { class: "goal-strip-stats" }, stat(t("debts.original"), money(debt.amount, debt.currency)), stat(t("debts.repaid"), money(debt.paid, debt.currency)), stat(t("debts.remaining"), money(debt.remaining, debt.currency))),
      progressBar(percent),
      h("p", { class: dueClass }, debt.due_on ? t("debts.due_on", { date: formatDay(debt.due_on) }) : t("debts.no_due")),
      debt.note ? h("p", { class: "debt-note" }, debt.note) : null,
      h("h3", { class: "card-title" }, t("debts.repayments")),
      debt.repayments.length > 0 ? h("ul", { class: "debt-repayments" }, debt.repayments.map(repaymentRow)) : h("p", { class: "bill-empty" }, t("debts.no_repayments")),
      form?.node,
    ];
    content.replaceChildren(...sections.filter(Boolean));
    return form;
  }

  function onKeyDown(event) {
    if (event.key === "Escape") {
      dispose();
    }
  }

  function dispose() {
    document.removeEventListener("keydown", onKeyDown);
    widgets.forEach((widget) => widget.dispose());
    backdrop.remove();
  }

  resetValues();
  const form = render();
  document.addEventListener("keydown", onKeyDown);
  document.body.append(backdrop);
  (focusForm && form ? form : { focus: () => close.focus() }).focus();
}
