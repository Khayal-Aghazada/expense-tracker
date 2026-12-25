import { api } from "../api.js";
import { formatVienna } from "../core/datetime.js";
import { formatPlain } from "../core/format.js";
import { confirmDialog } from "../core/dialog.js";
import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { control, withBusy } from "../core/field.js";
import { iconButton } from "../core/icon-button.js";
import { openModal } from "../core/modal.js";
import { notifyError, notifySuccess } from "../core/notify.js";
import { card, loadInto } from "../core/section.js";

const RATES_PATH = "/api/currency/rates";
const BASE_CODE = "EUR";
const MIN_RATE = 0.001;
const MAX_RATE = 1000;
const RATE_PATTERN = /^\d+([.,]\d{1,8})?$/;

function sourceOf(rate, rates) {
  if (rate.code === BASE_CODE) {
    return "base";
  }
  if (rate.is_manual) {
    return "manual";
  }
  return rates.stale || !rate.fetched_at ? "fallback" : "live";
}

function openRateForm(rate, onSaved) {
  const input = control("input", { type: "text", inputmode: "decimal", placeholder: "0.00", value: String(Number(rate.rate)) });
  const parse = () => Number(input.value.trim().replace(",", "."));
  openModal({
    title: t("rates.set_title", { code: rate.code }),
    fields: [
      { node: h("p", { class: "muted" }, t("rates.hint", { code: rate.code, min: formatPlain(MIN_RATE), max: formatPlain(MAX_RATE) })) },
      { name: "rate", label: t("rates.rate"), control: input },
    ],
    widgets: [],
    focus: input,
    validate: () => {
      const valid = RATE_PATTERN.test(input.value.trim()) && parse() >= MIN_RATE && parse() <= MAX_RATE;
      return valid ? {} : { rate: t("rates.error", { min: formatPlain(MIN_RATE), max: formatPlain(MAX_RATE) }) };
    },
    submit: async () => {
      onSaved(await api.put(`${RATES_PATH}/${rate.code}`, { rate: String(parse()) }));
    },
  });
}

export function createRates() {
  const body = h("div", { class: "rates-body" });
  const refreshButton = h("button", { class: "btn", type: "button", onClick: () => refresh(false, refreshButton) }, t("rates.refresh"));
  const forceButton = h("button", { class: "btn btn-danger", type: "button", onClick: forceRefresh }, t("rates.force"));
  const node = card(t("rates.title"), body, h("div", { class: "form-actions" }, forceButton, refreshButton));

  function show(rates) {
    return loadInto(body, async () => rates, buildTable);
  }

  async function reset(rate) {
    try {
      await show(await api.del(`${RATES_PATH}/${rate.code}`));
      notifySuccess(t("rates.reset_done", { code: rate.code }));
    } catch (error) {
      notifyError(error);
    }
  }

  async function refresh(force, button) {
    await withBusy(button, async () => {
      try {
        await show(await api.post(`${RATES_PATH}/refresh?force=${force}`));
        notifySuccess(t("rates.refreshed"));
      } catch (error) {
        notifyError(error);
      }
    });
  }

  async function forceRefresh() {
    if (await confirmDialog(t("rates.confirm_force"), t("rates.force_title"))) {
      await refresh(true, forceButton);
    }
  }

  function buildRow(rate, rates) {
    const source = sourceOf(rate, rates);
    const editable = rate.code !== BASE_CODE;
    return h(
      "tr",
      {},
      h("td", {}, rate.code),
      h("td", { class: "num" }, formatPlain(Number(rate.rate))),
      h("td", {}, h("span", { class: `chip ${source === "manual" ? "is-today" : "is-paid"}` }, t(`rates.source.${source}`))),
      h("td", {}, rate.fetched_at ? formatVienna(rate.fetched_at) : "—"),
      h("td", {}, editable && !rate.is_manual && rates.stale ? h("span", { class: "chip is-overdue", title: t("rates.since", { time: formatVienna(rates.stale_since) }) }, t("rates.stale")) : null),
      h(
        "td",
        { class: "num" },
        editable ? h("div", { class: "form-actions" }, rate.is_manual ? iconButton("undo", t("rates.reset"), () => reset(rate)) : null, iconButton("edit", t("rates.set_manual"), () => openRateForm(rate, show))) : null,
      ),
    );
  }

  function buildTable(rates) {
    return h(
      "table",
      { class: "data-table" },
      h("thead", {}, h("tr", {}, ["rates.currency", "rates.rate_usd", "rates.source", "rates.updated", "", ""].map((title, index) => h("th", { class: index === 1 ? "num" : "" }, title && t(title))))),
      h("tbody", {}, rates.rates.map((rate) => buildRow(rate, rates))),
    );
  }

  loadInto(body, () => api.get(RATES_PATH), buildTable);
  return node;
}
