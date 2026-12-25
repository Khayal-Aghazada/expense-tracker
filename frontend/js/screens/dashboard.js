import { api } from "../api.js";
import { categoryHex, categoryLabel, categoryName } from "../core/categories.js";
import { AXIS, createChart, themeColor } from "../core/chart.js";
import { h } from "../core/escape.js";
import { localized, t, tn } from "../core/i18n.js";
import { formatDay, formatDayMonth, formatMajor, formatPercent, formatWhole } from "../core/format.js";
import { notifyError } from "../core/notify.js";
import { segmented } from "../core/segmented.js";
import { dragHandle, sortable } from "../core/sortable.js";
import { createInsights } from "./insights.js";

const DASHBOARD_PATH = "/api/dashboard";
const CARD_ORDER_KEY = "dashboard.cards";
const CHART_ORDER_KEY = "dashboard.charts";
const PLACEHOLDER = "—";
const POINT_RADIUS = 3;
const BAR_RADIUS = 4;
const CATEGORY_MODES = [
  { value: "compare", text: "dashboard.compare" },
  { value: "expense", text: "dashboard.expenses" },
  { value: "income", text: "dashboard.income" },
];
const SERIES = {
  income: { valueField: "income", name: "type.income", color: "--income" },
  expense: { valueField: "expense", name: "type.expense", color: "--expense" },
};
const SERIES_BY_MODE = {
  compare: [SERIES.income, SERIES.expense],
  income: [SERIES.income],
  expense: [SERIES.expense],
};
const FADED_OPACITY = 0.5;
const FADED_INCOME = { ...SERIES.income, tag: "faded" };
const CATEGORY_SERIES_BY_MODE = {
  compare: [FADED_INCOME, SERIES.expense],
  income: [SERIES.income],
  expense: [SERIES.expense],
};
const TREND = new Map([
  [1, { arrow: "▲", tone: "is-expense" }],
  [-1, { arrow: "▼", tone: "is-income" }],
  [0, { arrow: "▬", tone: "" }],
]);
const METRICS = [
  { id: "balance", label: "metric.balance", read: (data) => data.total_balance },
  { id: "income", label: "metric.income", read: (data) => data.summary.income, tone: () => "is-income" },
  { id: "expenses", label: "metric.expenses", read: (data) => data.summary.expenses, tone: () => "is-expense" },
  { id: "net", label: "metric.net", read: (data) => data.summary.net, tone: (value) => (value < 0 ? "is-expense" : "is-income") },
  { id: "future", label: "metric.future", read: (data) => data.future_spendings },
  { id: "repetitive", label: "metric.repetitive", read: (data) => data.repetitive_spendings },
  { id: "debts_owed", label: "debts.owed_to_me", read: (data) => data.debts_owed_to_me, tone: () => "is-income" },
  { id: "debts_owe", label: "debts.i_owe", read: (data) => data.debts_i_owe, tone: () => "is-expense" },
  { id: "month", label: "metric.month", read: (data) => data.month_over_month.current, change: (data) => data.month_over_month.change_percent },
  { id: "week", label: "metric.week", read: (data) => data.week_over_week.current, change: (data) => data.week_over_week.change_percent },
];

const valueAxis = { ...AXIS, beginAtZero: true, ticks: { callback: formatWhole } };
const hiddenGrid = { ...AXIS, grid: { display: false } };
const dayAxis = {
  ...hiddenGrid,
  ticks: {
    maxRotation: 0,
    callback(value) {
      return formatDayMonth(this.getLabelForValue(value));
    },
  },
};

function dataset(series, rows) {
  return { label: t(series.name), data: rows.map((row) => row[series.valueField]), borderColor: () => themeColor(series.color), backgroundColor: () => themeColor(series.color) };
}

function categoryDataset(series, rows) {
  const alpha = series.tag === "faded" ? FADED_OPACITY : 1;
  return { ...dataset(series, rows), backgroundColor: rows.map(({ category }) => categoryHex(category, alpha)) };
}

function renderChange(node, percent) {
  if (percent === null) {
    node.className = "metric-change";
    node.textContent = PLACEHOLDER;
    return;
  }
  const value = Number(percent);
  const { arrow, tone } = TREND.get(Math.sign(value));
  node.className = `metric-change ${tone}`.trim();
  node.textContent = `${arrow} ${formatPercent(Math.abs(value))}%`;
}

function metricCard(metric) {
  const value = h("div", { class: "metric-value" }, PLACEHOLDER);
  const change = metric.change ? h("div", { class: "metric-change" }, PLACEHOLDER) : null;
  const node = h("article", { class: "card metric", "data-id": metric.id }, dragHandle(), h("div", { class: "card-title" }, t(metric.label)), value, change);

  function update(data) {
    const amount = Number(metric.read(data));
    value.className = `metric-value ${metric.tone?.(amount) ?? ""}`.trim();
    value.replaceChildren(formatMajor(amount), h("span", { class: "metric-currency" }, data.currency));
    if (change) {
      renderChange(change, metric.change(data));
    }
  }

  return { node, update };
}

function chartPanel(id, title, controls = null) {
  const canvas = h("div", { class: "chart-canvas" });
  const empty = h("div", { class: "chart-empty", hidden: true }, t("dashboard.no_data"));
  const body = h("div", { class: "chart-body" }, canvas, empty);
  const node = h(
    "article",
    { class: "card chart-card", "data-id": id },
    h("header", { class: "panel-head" }, h("h3", { class: "card-title" }, title), controls, dragHandle()),
    body,
  );

  function setEmpty(isEmpty) {
    empty.hidden = !isEmpty;
    body.classList.toggle("is-empty", isEmpty);
  }

  return { node, canvas, setEmpty };
}

function trendChart(host) {
  return createChart(host, {
    type: "line",
    data: { labels: [], datasets: [] },
    options: {
      interaction: { mode: "index", intersect: false },
      elements: { point: { radius: POINT_RADIUS }, line: { borderWidth: 2 } },
      scales: { x: dayAxis, y: valueAxis },
      plugins: {
        tooltip: {
          callbacks: {
            title: ([item]) => formatDay(item.label),
            label: ({ dataset: { label }, parsed }) => `${label}: ${formatMajor(parsed.y)}`,
          },
        },
      },
    },
  });
}

function categoryChart(host) {
  return createChart(host, {
    type: "bar",
    data: { labels: [], datasets: [] },
    options: {
      indexAxis: "y",
      interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: ({ dataset: { label }, parsed }) => `${label}: ${formatMajor(parsed.x)}` } } },
      elements: { bar: { borderRadius: BAR_RADIUS } },
      scales: { x: valueAxis, y: hiddenGrid },
    },
  });
}

function trendRows(daily) {
  return daily.map(({ date, income, expense }) => ({ date, income: Number(income), expense: Number(expense) }));
}

function categoryRows(points, mode) {
  const rows = new Map();
  for (const { category, type, amount } of points) {
    const row = rows.get(category) ?? { category, income: 0, expense: 0 };
    row[type.toLowerCase()] += Number(amount);
    rows.set(category, row);
  }
  const weight = (row) => (mode === "compare" ? row.income + row.expense : row[mode]);
  return [...rows.values()].filter((row) => weight(row) > 0).sort((a, b) => weight(b) - weight(a));
}

export function createDashboard(blocks = [], { onFlagged } = {}) {
  const cards = METRICS.map(metricCard);
  const trend = chartPanel("trend", t("dashboard.daily_trend"));
  const categories = chartPanel("categories", t("dashboard.categories"), segmented(localized(CATEGORY_MODES), "compare", changeMode).node);
  const insights = createInsights();
  const legend = h("ul", { class: "cat-legend" });
  const legendNote = h("p", { class: "cat-legend-note" }, t("dashboard.compare_note"));
  categories.node.append(legend, legendNote);
  const budgetChip = h("span", { class: "chip", hidden: true });
  const flaggedChip = h("button", { class: "chip is-today chip-action", type: "button", hidden: true, onClick: () => onFlagged?.() });
  const cardsNode = h("div", { class: "metrics" }, cards.map((card) => card.node));
  const chartsNode = h("div", { class: "charts" }, trend.node, categories.node, insights.node, blocks);
  const node = h("section", { class: "dashboard" }, h("div", { class: "dashboard-flags" }, budgetChip, flaggedChip), cardsNode, chartsNode);
  let charts = null;
  let data = null;
  let mode = "compare";
  let lastQuery = null;
  let token = 0;

  sortable(cardsNode, CARD_ORDER_KEY);
  sortable(chartsNode, CHART_ORDER_KEY);

  function ensureCharts() {
    charts ??= { trend: trendChart(trend.canvas), categories: categoryChart(categories.canvas) };
  }

  function renderCategories() {
    const rows = categoryRows(data.categories, mode);
    categories.setEmpty(rows.length === 0);
    charts.categories.data.labels = rows.map((row) => categoryName(row.category));
    charts.categories.data.datasets = CATEGORY_SERIES_BY_MODE[mode].map((series) => categoryDataset(series, rows));
    charts.categories.update();
    legend.replaceChildren(...rows.map(({ category }) => h("li", { class: "cat-legend-item" }, categoryLabel(category))));
    legendNote.hidden = mode !== "compare";
  }

  function changeMode(value) {
    mode = value;
    if (data && charts) {
      renderCategories();
    }
  }

  function setLoading(loading) {
    node.classList.toggle("is-loading", loading);
  }

  function renderBudgetChip() {
    const { warning, exceeded } = data.budgets;
    budgetChip.hidden = warning + exceeded === 0;
    budgetChip.className = `chip ${exceeded > 0 ? "is-overdue" : "is-today"}`;
    budgetChip.textContent = tn("budget.near", warning + exceeded);
  }

  function renderFlaggedChip() {
    flaggedChip.hidden = data.flagged_count === 0;
    flaggedChip.textContent = tn("alerts.flagged", data.flagged_count);
  }

  function render() {
    renderBudgetChip();
    renderFlaggedChip();
    insights.update(data.insights, data.currency);
    cards.forEach((card) => card.update(data));
    trend.setEmpty(data.daily.length === 0);
    const rows = trendRows(data.daily);
    charts.trend.data.labels = rows.map((row) => row.date);
    charts.trend.data.datasets = SERIES_BY_MODE.compare.map((series) => dataset(series, rows));
    charts.trend.update();
    renderCategories();
  }

  async function load(query, force = false) {
    if (query === lastQuery && !force) {
      return;
    }
    lastQuery = query;
    const current = ++token;
    ensureCharts();
    setLoading(true);
    try {
      const result = await api.get(`${DASHBOARD_PATH}?${query}`);
      if (current === token) {
        data = result;
        setLoading(false);
        render();
      }
    } catch (error) {
      if (current === token) {
        lastQuery = null;
        setLoading(false);
        notifyError(error);
      }
    }
  }

  return { node, load, dispose: () => Object.values(charts ?? {}).forEach((chart) => chart.destroy()) };
}
