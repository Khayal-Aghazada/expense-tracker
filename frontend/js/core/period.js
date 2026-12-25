import { h } from "./escape.js";
import { control } from "./field.js";
import { t } from "./i18n.js";
import { createPopover } from "./popover.js";
import { viennaNow } from "./transactions.js";

const CUSTOM = "custom";
const DAY_LENGTH = 10;
const THREE_MONTHS = 2;
const PRESETS = [
  { id: "this_week", text: "reports.this_week", range: weekRange },
  { id: "this_month", text: "reports.this_month", range: (today) => monthRange(today, 0) },
  { id: "last_month", text: "reports.last_month", range: (today) => monthRange(today, -1) },
  { id: "last_3_months", text: "reports.last_3_months", range: (today) => ({ from: new Date(today.getFullYear(), today.getMonth() - THREE_MONTHS, 1), to: today }) },
  { id: "this_year", text: "reports.this_year", range: (today) => ({ from: new Date(today.getFullYear(), 0, 1), to: today }) },
];

export const DEFAULT_PERIOD = { preset: "this_month", from: null, to: null };

function weekRange(today) {
  const offset = (today.getDay() + 6) % 7;
  return { from: new Date(today.getFullYear(), today.getMonth(), today.getDate() - offset), to: today };
}

function monthRange(today, shift) {
  return { from: new Date(today.getFullYear(), today.getMonth() + shift, 1), to: new Date(today.getFullYear(), today.getMonth() + shift + 1, 0) };
}

function toDay(date) {
  const pad = (value) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

function viennaToday() {
  const [year, month, day] = viennaNow().slice(0, DAY_LENGTH).split("-").map(Number);
  return new Date(year, month - 1, day);
}

export function periodRange(period) {
  if (period.preset === CUSTOM) {
    return { date_from: period.from, date_to: period.to };
  }
  const preset = PRESETS.find(({ id }) => id === period.preset) ?? PRESETS.find(({ id }) => id === DEFAULT_PERIOD.preset);
  const { from, to } = preset.range(viennaToday());
  return { date_from: toDay(from), date_to: toDay(to) };
}

function sorted(from, to) {
  return from && to && from > to ? { from: to, to: from } : { from, to };
}

function customBody(view) {
  const { date_from: from, date_to: to } = periodRange(view.get().period);
  const inputs = { from: control("input", { type: "date", value: from ?? "" }), to: control("input", { type: "date", value: to ?? "" }) };

  function change() {
    const range = sorted(inputs.from.value || null, inputs.to.value || null);
    inputs.from.value = range.from ?? "";
    inputs.to.value = range.to ?? "";
    view.set({ period: { preset: CUSTOM, ...range } });
  }

  Object.values(inputs).forEach((input) => input.addEventListener("change", change));
  const labelled = (key, input) => h("label", { class: "popover-field" }, h("span", { class: "field-label" }, t(key)), input);
  return h("div", { class: "popover-form" }, labelled("common.from", inputs.from), labelled("common.to", inputs.to));
}

export function createPeriodControl(view, label = t("period.label")) {
  const customPill = h("button", { class: "pill", type: "button", "aria-haspopup": "dialog", "aria-expanded": "false" }, t("period.custom"));
  const pillButtons = PRESETS.map((preset) => h("button", { class: "pill", type: "button", onClick: () => choose(preset.id) }, t(preset.text)));
  const pills = h("div", { class: "period-pills", role: "group", "aria-label": label }, pillButtons, customPill);
  const options = [...PRESETS.map(({ id, text }) => ({ id, text: t(text) })), { id: CUSTOM, text: t("period.custom") }];
  const select = control("select", { class: "pill-input period-select", "aria-label": label, "aria-haspopup": "dialog", "aria-expanded": "false" }, options.map(({ id, text }) => h("option", { value: id }, text)));
  const popover = createPopover({ anchor: () => (pills.offsetParent ? customPill : select), label: t("period.custom"), content: h("div") });

  function choose(id) {
    if (id !== CUSTOM) {
      popover.close();
      view.set({ period: { preset: id, from: null, to: null } });
      return;
    }
    const { date_from: from, date_to: to } = periodRange(view.get().period);
    view.set({ period: { preset: CUSTOM, from, to } });
    popover.panel.replaceChildren(customBody(view));
    popover.open();
  }

  function sync() {
    const { preset } = view.get().period;
    pillButtons.forEach((button, index) => button.classList.toggle("is-active", PRESETS[index].id === preset));
    customPill.classList.toggle("is-active", preset === CUSTOM);
    select.value = preset;
  }

  function dispose() {
    unsubscribe();
    popover.dispose();
  }

  customPill.addEventListener("click", () => (popover.isOpen() ? popover.close(true) : choose(CUSTOM)));
  select.addEventListener("change", () => choose(select.value));
  const unsubscribe = view.subscribe(sync);
  sync();
  return { pills, select, dispose };
}
