import { api } from "../api.js";
import { categoryName, categoryOptions } from "../core/categories.js";
import { h } from "../core/escape.js";
import { applyErrors, control, field, textArea } from "../core/field.js";
import { CURRENCIES, formatMajor, toApiAmount } from "../core/format.js";
import { LANGUAGES, getLanguage, setLanguage, t } from "../core/i18n.js";
import { segmented } from "../core/segmented.js";
import { state } from "../core/state.js";
import { categoriesFor, defaultCategory, toPayload, transactionTypes, viennaNow } from "../core/transactions.js";
import { AMOUNT_PATTERN as BALANCE_PATTERN, MAX_LABEL_LENGTH } from "./card-form.js";
import { AMOUNT_PATTERN, MAX_COMMENT_LENGTH } from "./transaction-form.js";

const PROFILE_PATH = "/api/account/profile";
const CARDS_PATH = "/api/cards";
const TRANSACTIONS_PATH = "/api/transactions";
const LAST_DIGITS = /^\d{4}$/;
const DEFAULT_TYPE = "EXPENSE";

function options(items, current) {
  return items.map((item) => {
    const { value, text } = typeof item === "object" ? item : { value: item, text: item };
    return h("option", { value, selected: value === current }, text);
  });
}

function errorsOf(rules) {
  return Object.fromEntries(rules.filter(([failed]) => failed).map(([, name, message]) => [name, message]));
}

function validated(fields, rules) {
  const errors = errorsOf(rules);
  applyErrors(fields, errors);
  return Object.keys(errors).length === 0;
}

export function welcomeStep(ctx) {
  const language = control("select", {}, options(LANGUAGES.map((code) => ({ value: code, text: t(`language.${code}`) })), getLanguage()));
  const currency = control("select", {}, options(CURRENCIES, ctx.currency));
  const fields = { language: field(t("topbar.language"), language), currency: field(t("onboarding.currency"), currency) };
  return {
    title: t("onboarding.welcome_title"),
    hint: t("onboarding.welcome_hint"),
    nodes: [fields.language.node, fields.currency.node],
    primary: t("onboarding.continue"),
    focus: language,
    async submit() {
      const profile = await api.patch(PROFILE_PATH, { language: language.value, preferred_currency: currency.value });
      Object.assign(state.user, profile);
      ctx.currency = profile.preferred_currency;
      ctx.afterAdvance = () => setLanguage(profile.language);
      return true;
    },
  };
}

export function cardStep(ctx) {
  const label = control("input", { type: "text", maxlength: MAX_LABEL_LENGTH, value: ctx.card?.label ?? "", placeholder: t("onboarding.card_label_hint") });
  const currency = control("select", { disabled: Boolean(ctx.card) }, options(CURRENCIES, ctx.card?.currency ?? ctx.currency));
  const balance = control("input", { type: "text", inputmode: "decimal", placeholder: "0.00", value: ctx.card ? Number(ctx.card.amount).toFixed(2) : "" });
  const digits = control("input", { type: "text", inputmode: "numeric", maxlength: 4, placeholder: t("onboarding.card_digits_hint") });
  const fields = {
    label: field(t("card.label"), label),
    currency: field(t("common.currency"), currency),
    balance: field(t("onboarding.starting_balance"), balance),
    digits: field(t("onboarding.card_digits"), digits),
  };
  return {
    title: t("onboarding.card_title"),
    hint: t("onboarding.card_hint"),
    nodes: Object.values(fields).map((entry) => entry.node),
    primary: t("onboarding.continue"),
    focus: label,
    async submit() {
      if (ctx.card) {
        return true;
      }
      const valid = validated(fields, [
        [!label.value.trim(), "label", t("card.error_label", { max: MAX_LABEL_LENGTH })],
        [!BALANCE_PATTERN.test(balance.value.trim()), "balance", t("card.error_amount")],
        [digits.value.trim() !== "" && !LAST_DIGITS.test(digits.value.trim()), "digits", t("onboarding.error_digits")],
      ]);
      if (!valid) {
        return false;
      }
      const payload = { label: label.value.trim(), amount: toApiAmount(balance.value.trim().replace(",", ".")), currency: currency.value };
      if (digits.value.trim()) {
        payload.number = digits.value.trim();
      }
      ctx.card = await api.post(CARDS_PATH, payload);
      ctx.cards = await api.get(CARDS_PATH);
      return true;
    },
  };
}

export function transactionStep(ctx) {
  const values = { type: DEFAULT_TYPE, category: defaultCategory(DEFAULT_TYPE), card_id: ctx.card?.id ?? ctx.cards[0]?.id ?? null, comments: "" };
  const category = control("select");
  const fillCategories = () => category.replaceChildren(...options(categoryOptions(categoriesFor(values.type)), values.category));
  fillCategories();
  category.addEventListener("change", () => {
    values.category = category.value;
  });
  const type = segmented(transactionTypes(), values.type, (value) => {
    values.type = value;
    values.category = defaultCategory(value);
    fillCategories();
  });
  const amount = control("input", { type: "text", inputmode: "decimal", placeholder: "0.00" });
  const card = control("select", {}, options(ctx.cards.map(({ id, label }) => ({ value: id, text: label })), values.card_id));
  card.addEventListener("change", () => {
    values.card_id = Number(card.value);
  });
  const fields = {
    amount: field(t("overview.amount"), amount),
    category: field(t("overview.category"), category),
    card: field(t("overview.card"), card),
    comment: field(t("common.comment"), textArea(values, "comments", { maxlength: MAX_COMMENT_LENGTH })),
  };
  return {
    title: t("onboarding.transaction_title"),
    hint: t("onboarding.transaction_hint"),
    nodes: [type.node, fields.amount.node, fields.category.node, fields.card.node, fields.comment.node],
    primary: t("onboarding.continue"),
    focus: amount,
    async submit() {
      const valid = validated(fields, [
        [!AMOUNT_PATTERN.test(amount.value.trim()) || Number(amount.value.replace(",", ".")) <= 0, "amount", t("common.error_amount_positive")],
        [!values.category, "category", t("transaction.error_category")],
        [!ctx.cards.some(({ id }) => id === values.card_id), "card", t("transaction.error_card")],
        [values.comments.length > MAX_COMMENT_LENGTH, "comment", t("common.at_most", { max: MAX_COMMENT_LENGTH })],
      ]);
      if (!valid) {
        return false;
      }
      ctx.transaction = await api.post(TRANSACTIONS_PATH, toPayload({ ...values, amount: amount.value.trim(), occurred_at: viennaNow(), tags: [] }));
      ctx.cards = await api.get(CARDS_PATH);
      ctx.redraw();
      return false;
    },
  };
}

export function balanceStep(ctx) {
  const card = ctx.cards.find(({ id }) => id === ctx.transaction.card_id);
  return {
    title: t("onboarding.saved_title"),
    hint: t("onboarding.saved_hint"),
    nodes: [h("p", { class: "onboarding-balance" }, t("onboarding.new_balance", { card: card.label, balance: formatMajor(Number(card.amount)), currency: card.currency }))],
    primary: t("onboarding.continue"),
    focus: null,
    submit: async () => true,
  };
}

export function doneStep(ctx, shortcuts) {
  const card = ctx.cards.find(({ id }) => id === (ctx.transaction?.card_id ?? ctx.card?.id ?? ctx.cards[0]?.id));
  const lines = [
    t("onboarding.summary_currency", { currency: ctx.currency }),
    card && t("onboarding.summary_card", { card: card.label, balance: formatMajor(Number(card.amount)), currency: card.currency }),
    ctx.transaction && t("onboarding.summary_transaction", { category: categoryName(ctx.transaction.category), amount: formatMajor(Number(ctx.transaction.amount)), currency: ctx.transaction.currency }),
  ];
  return {
    title: t("onboarding.done_title"),
    hint: t("onboarding.done_hint"),
    nodes: [
      h("ul", { class: "onboarding-summary" }, lines.filter(Boolean).map((line) => h("li", {}, line))),
      h("div", { class: "onboarding-shortcuts" }, shortcuts.map(({ label, onClick }) => h("button", { class: "btn btn-ghost", type: "button", onClick }, label))),
    ],
    primary: t("onboarding.finish"),
    focus: null,
    submit: async () => true,
  };
}
