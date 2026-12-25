import { categoryName } from "./categories.js";
import { formatDay, formatMajor, formatPercent, formatWeekday } from "./format.js";
import { t } from "./i18n.js";

const MONEY_KEYS = ["amount", "average", "projected", "net", "income", "current", "previous"];
const NEGATIVE_SAVINGS = "savings_rate_negative";
const SEVERITY_TONES = { warning: "is-overdue", good: "is-income", info: "is-upcoming" };
const ICONS = {
  biggest_expense: "debts",
  top_category: "pie",
  category_increase: "trendup",
  category_decrease: "trenddown",
  total_up: "trendup",
  total_down: "trenddown",
  savings_rate: "goals",
  daily_average: "calendar",
  busiest_weekday: "calendar",
  no_spend_days: "check",
};
const CHIPS = {
  biggest_expense: (p) => p.amount,
  top_category: (p) => p.percent,
  category_increase: (p) => `+${p.percent}`,
  category_decrease: (p) => `−${p.percent}`,
  total_up: (p) => `+${p.percent}`,
  total_down: (p) => `−${p.percent}`,
  savings_rate: (p) => p.percent,
  daily_average: (p) => p.projected,
  busiest_weekday: (p) => p.amount,
  no_spend_days: (p) => String(p.count),
};

function formatParam(key, value, currency) {
  if (MONEY_KEYS.includes(key)) {
    return `${formatMajor(Math.abs(Number(value)))} ${currency}`;
  }
  const formatters = {
    percent: () => `${formatPercent(Math.abs(Number(value)))}%`,
    category: () => categoryName(value),
    date: () => formatDay(value),
    weekday: () => formatWeekday(Number(value)),
  };
  return formatters[key]?.() ?? String(value);
}

function formatParams(params, currency) {
  return Object.fromEntries(Object.entries(params).map(([key, value]) => [key, formatParam(key, value, currency)]));
}

function sentenceKey(insight) {
  return insight.code === "savings_rate" && Number(insight.params.net) < 0 ? NEGATIVE_SAVINGS : insight.code;
}

export function insightSentence(insight, currency) {
  return t(`insight.${sentenceKey(insight)}`, formatParams(insight.params, currency));
}

export function insightChip(insight, currency) {
  return CHIPS[insight.code](formatParams(insight.params, currency));
}

export function insightTone(insight) {
  return SEVERITY_TONES[insight.severity];
}

export function insightIcon(insight) {
  return ICONS[insight.code];
}
