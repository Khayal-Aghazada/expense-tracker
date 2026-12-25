import { VIENNA } from "./transactions.js";
import { locale } from "./i18n.js";

const HAS_ZONE = /(Z|[+-]\d{2}:?\d{2})$/;
const MISSING = "—";
const OPTIONS = { timeZone: VIENNA, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
const formatters = new Map();

function formatter() {
  if (!formatters.has(locale())) {
    formatters.set(locale(), new Intl.DateTimeFormat(locale(), OPTIONS));
  }
  return formatters.get(locale());
}

export function formatVienna(iso) {
  if (!iso) {
    return MISSING;
  }
  return formatter().format(new Date(HAS_ZONE.test(iso) ? iso : `${iso}Z`));
}
