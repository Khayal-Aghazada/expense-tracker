import { h } from "./escape.js";
import { onThemeChange } from "./theme.js";

const { Chart } = window;
const TOOLTIP_RADIUS = 10;
const LEGEND_BOX = 8;

Chart.defaults.font.family = getComputedStyle(document.documentElement).getPropertyValue("--font");
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.plugins.legend.position = "top";
Chart.defaults.plugins.legend.align = "end";
Chart.defaults.plugins.legend.labels.usePointStyle = true;
Chart.defaults.plugins.legend.labels.boxWidth = LEGEND_BOX;
Object.assign(Chart.defaults.plugins.tooltip, { borderWidth: 1, cornerRadius: TOOLTIP_RADIUS, padding: 10 });

export const AXIS = { border: { display: false } };

export function themeColor(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function applyTheme() {
  const tooltip = Chart.defaults.plugins.tooltip;
  Chart.defaults.color = themeColor("--chart-text");
  Chart.defaults.borderColor = themeColor("--chart-grid");
  Chart.defaults.scale.ticks.color = Chart.defaults.color;
  Chart.defaults.scale.grid.color = Chart.defaults.borderColor;
  tooltip.backgroundColor = themeColor("--tooltip-bg");
  tooltip.borderColor = themeColor("--tooltip-border");
  tooltip.titleColor = themeColor("--tooltip-text");
  tooltip.bodyColor = themeColor("--tooltip-text");
  Object.values(Chart.instances).forEach((chart) => chart.update("none"));
}

applyTheme();
onThemeChange(applyTheme);

export function createChart(host, config) {
  const canvas = h("canvas");
  host.append(canvas);
  return new Chart(canvas, config);
}
