import { categoryName } from "./categories.js";
import { h } from "./escape.js";
import { formatMajor, toMajor } from "./format.js";
import { t } from "./i18n.js";
import { icon } from "./icons.js";

const UNUSUAL_AMOUNT = "UNUSUAL_AMOUNT";
const TIME_START = 11;
const TIME_END = 16;

export function flagText(flag) {
  if (flag.kind === UNUSUAL_AMOUNT) {
    return t("alerts.unusual", { median: formatMajor(toMajor(flag.median)), category: categoryName(flag.category) });
  }
  return t("alerts.duplicate", { time: flag.duplicate_of_at.slice(TIME_START, TIME_END) });
}

export function flagMarker(flags) {
  const text = flags.map(flagText).join("\n");
  return h("span", { class: "flag-marker", role: "img", title: text, "aria-label": text }, icon("flag"));
}
