import { api } from "../api.js";
import { h } from "../core/escape.js";
import { CURRENCIES } from "../core/format.js";
import { t } from "../core/i18n.js";
import { formatMajor } from "../core/format.js";
import { notifyError } from "../core/notify.js";

const CARDS_PATH = "/api/cards";
const MINOR_FACTOR = 100;

function sumByCurrency(cards) {
  const totals = new Map();
  for (const card of cards) {
    totals.set(card.currency, (totals.get(card.currency) ?? 0) + Math.round(Number(card.amount) * MINOR_FACTOR));
  }
  return totals;
}

function metric(currency, minor) {
  return h("div", { class: "card metric" }, h("span", { class: "card-title" }, currency), h("span", { class: "metric-value" }, formatMajor(minor / MINOR_FACTOR)));
}

export function createTotals() {
  const row = h("div", { class: "metrics" });
  const node = h("section", { class: "section-block" }, h("h2", { class: "card-title section-title" }, t("totals.title")), row);
  node.hidden = true;

  async function load() {
    try {
      const totals = sumByCurrency(await api.get(CARDS_PATH));
      row.replaceChildren(...CURRENCIES.filter((code) => totals.has(code)).map((code) => metric(code, totals.get(code))));
      node.hidden = row.children.length === 0;
    } catch (error) {
      notifyError(error);
    }
  }

  return { node, load };
}
