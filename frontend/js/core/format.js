import { locale } from "./i18n.js";

export const CURRENCIES = ["EUR", "AZN", "USD"];
const MONEY_DECIMALS = 2;
const MINUTE_LENGTH = 16;
const UTC = "UTC";
const DAY_OPTIONS = { day: "2-digit", month: "2-digit", year: "numeric" };
const WEEKDAY_DAY_OPTIONS = { weekday: "short", day: "numeric", month: "short" };
const DAY_MONTH_OPTIONS = { day: "2-digit", month: "2-digit" };
const MONTH_OPTIONS = { month: "long", year: "numeric" };
const WEEKDAY_OPTIONS = { weekday: "long" };
const MONDAY = Date.UTC(2024, 0, 1);
const DAY_MS = 86400000;
const WALL_CLOCK_OPTIONS = { ...DAY_OPTIONS, hour: "2-digit", minute: "2-digit", hourCycle: "h23" };
const formatters = new Map();

function formatter(options) {
  const key = `${locale()}${JSON.stringify(options)}`;
  if (!formatters.has(key)) {
    formatters.set(key, new Intl.DateTimeFormat(locale(), options));
  }
  return formatters.get(key);
}

export function toMajor(amount) {
  return Number(amount);
}

export function formatMajor(value) {
  return value.toLocaleString(locale(), { minimumFractionDigits: MONEY_DECIMALS, maximumFractionDigits: MONEY_DECIMALS });
}

export function formatWhole(value) {
  return value.toLocaleString(locale(), { maximumFractionDigits: 0 });
}

const RELATIVE_STEPS = [
  ["day", 86400000],
  ["hour", 3600000],
  ["minute", 60000],
];

export function formatRelative(isoDateTime, now = Date.now()) {
  const elapsed = Date.parse(isoDateTime) - now;
  const [unit, size] = RELATIVE_STEPS.find(([, step]) => Math.abs(elapsed) >= step) ?? ["minute", 60000];
  return new Intl.RelativeTimeFormat(locale(), { numeric: "auto" }).format(Math.trunc(elapsed / size), unit);
}

export function formatPlain(value) {
  return value.toLocaleString(locale(), { maximumFractionDigits: 8, useGrouping: false });
}

export function formatPercent(value) {
  return value.toLocaleString(locale(), { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

export function formatDay(isoDate) {
  return formatter({ ...DAY_OPTIONS, timeZone: UTC }).format(Date.parse(`${isoDate}T00:00:00Z`));
}

export function formatMonth(isoMonth) {
  return formatter({ ...MONTH_OPTIONS, timeZone: UTC }).format(Date.parse(`${isoMonth}-01T00:00:00Z`));
}

export function formatWeekday(index) {
  return formatter({ ...WEEKDAY_OPTIONS, timeZone: UTC }).format(MONDAY + index * DAY_MS);
}

export function formatWeekdayDay(date, timeZone) {
  return formatter({ ...WEEKDAY_DAY_OPTIONS, timeZone }).format(date);
}

export function formatDayMonth(isoDate) {
  return formatter({ ...DAY_MONTH_OPTIONS, timeZone: UTC }).format(Date.parse(`${isoDate}T00:00:00Z`));
}

export function formatWallClock(isoDateTime) {
  return formatter({ ...WALL_CLOCK_OPTIONS, timeZone: UTC }).format(Date.parse(`${isoDateTime.slice(0, MINUTE_LENGTH)}:00Z`));
}

export function toApiAmount(value) {
  return Number(value).toFixed(MONEY_DECIMALS);
}
