import { api } from "../api.js";
import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { dateInput, textArea } from "../core/field.js";
import { notifyError } from "../core/notify.js";
import { openModal } from "../core/modal.js";
import { createSelect } from "../core/select.js";
import { toTransferPayload } from "../core/transfers.js";
import { viennaNow } from "../core/transactions.js";

const CONVERT_PATH = "/api/currency/convert";
const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const MAX_COMMENT_LENGTH = 1000;
const RATE_PROBE = 10000;
const RATE_DECIMALS = 4;
const MONEY_DECIMALS = 2;

function initialValues(transfer, cards) {
  if (transfer) {
    return {
      occurred_at: transfer.occurred_at,
      from_card_id: transfer.from_card_id,
      to_card_id: transfer.to_card_id,
      amount_out: transfer.amount_out.toFixed(MONEY_DECIMALS),
      amount_in: transfer.amount_in.toFixed(MONEY_DECIMALS),
      comments: transfer.comments ?? "",
      version: transfer.version,
    };
  }
  return { occurred_at: viennaNow(), from_card_id: cards[0]?.id ?? null, to_card_id: cards[1]?.id ?? null, amount_out: "", amount_in: "", comments: "" };
}

function validAmount(text) {
  return AMOUNT_PATTERN.test(text.trim()) && Number(text.replace(",", ".")) > 0;
}

function validate(values, cards, crossCurrency) {
  const errors = {};
  if (!cards.some((card) => card.id === values.from_card_id)) {
    errors.from_card_id = t("transfer.error_from");
  }
  if (!cards.some((card) => card.id === values.to_card_id)) {
    errors.to_card_id = t("transfer.error_to");
  } else if (values.to_card_id === values.from_card_id) {
    errors.to_card_id = t("transfer.error_same_card");
  }
  if (!validAmount(values.amount_out)) {
    errors.amount_out = t("common.error_amount_positive");
  }
  if (crossCurrency && !validAmount(values.amount_in)) {
    errors.amount_in = t("common.error_amount_positive");
  }
  if (!values.occurred_at) {
    errors.occurred_at = t("transaction.error_date");
  }
  if (values.comments.length > MAX_COMMENT_LENGTH) {
    errors.comments = t("common.at_most", { max: MAX_COMMENT_LENGTH });
  }
  return errors;
}

function amountInput(value, onInput) {
  const input = h("input", { class: "amount-input", type: "text", inputmode: "decimal", placeholder: "0.00", autocomplete: "off", value });
  input.addEventListener("input", () => onInput(input));
  return input;
}

export function openTransferForm({ transfer, cards, onSubmit }) {
  const values = initialValues(transfer, cards);
  const rates = new Map();
  let edited = Boolean(transfer);

  const currencyOf = (id) => cards.find((card) => card.id === id)?.currency ?? null;
  const isCross = () => {
    const source = currencyOf(values.from_card_id);
    const target = currencyOf(values.to_card_id);
    return Boolean(source && target && source !== target);
  };

  const hint = h("p", { class: "field-hint" });
  const amountOut = amountInput(values.amount_out, (input) => {
    values.amount_out = input.value;
    prefill();
  });
  const amountIn = amountInput(values.amount_in, (input) => {
    values.amount_in = input.value;
    edited = true;
  });
  const items = cards.map(({ id, label, currency }) => ({ value: id, text: `${label} · ${currency}` }));
  const from = createSelect({ items, value: values.from_card_id, placeholder: t("transaction.select_card"), searchable: true, onChange: (value) => cardChanged("from_card_id", value) });
  const to = createSelect({ items, value: values.to_card_id, placeholder: t("transaction.select_card"), searchable: true, onChange: (value) => cardChanged("to_card_id", value) });

  async function rateFor(source, target) {
    const key = `${source}>${target}`;
    if (!rates.has(key)) {
      const converted = await api.get(`${CONVERT_PATH}?${new URLSearchParams({ amount: RATE_PROBE.toFixed(MONEY_DECIMALS), from: source, to: target })}`);
      rates.set(key, Number(converted.amount) / RATE_PROBE);
    }
    return rates.get(key);
  }

  function prefill() {
    const rate = rates.get(`${currencyOf(values.from_card_id)}>${currencyOf(values.to_card_id)}`);
    if (!edited && rate !== undefined && validAmount(values.amount_out)) {
      values.amount_in = (Number(values.amount_out.replace(",", ".")) * rate).toFixed(MONEY_DECIMALS);
      amountIn.value = values.amount_in;
    }
  }

  async function cardChanged(name, value) {
    values[name] = value;
    modal.rows.amount_in.hidden = !isCross();
    hint.textContent = "";
    if (!isCross()) {
      return;
    }
    const source = currencyOf(values.from_card_id);
    const target = currencyOf(values.to_card_id);
    try {
      const rate = await rateFor(source, target);
      hint.textContent = t("transfer.rate_hint", { from: source, to: target, rate: rate.toFixed(RATE_DECIMALS) });
      prefill();
    } catch (error) {
      notifyError(error);
    }
  }

  const modal = openModal({
    title: transfer ? t("transfer.edit") : t("transfer.add"),
    focus: amountOut,
    widgets: [from, to],
    validate: () => validate(values, cards, isCross()),
    submit: () => onSubmit(toTransferPayload(values, isCross())),
    fields: [
      { name: "from_card_id", label: t("transfer.from_card"), control: from.node },
      { name: "to_card_id", label: t("transfer.to_card"), control: to.node },
      { name: "amount_out", label: t("transfer.amount_out"), control: amountOut },
      { name: "amount_in", label: t("transfer.amount_in"), control: h("div", {}, amountIn, hint) },
      { name: "occurred_at", label: t("transaction.date_time"), control: dateInput(values, "occurred_at", { type: "datetime-local" }) },
      { name: "comments", label: t("common.comment"), control: textArea(values, "comments", { maxlength: MAX_COMMENT_LENGTH }) },
    ],
  });
  modal.rows.amount_in.hidden = !isCross();
  if (isCross()) {
    cardChanged("from_card_id", values.from_card_id);
  }
}
