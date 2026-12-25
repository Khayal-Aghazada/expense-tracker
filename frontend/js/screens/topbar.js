import { h } from "../core/escape.js";
import { formatWeekdayDay } from "../core/format.js";
import { t } from "../core/i18n.js";
import { createPeriodControl } from "../core/period.js";
import { VIENNA } from "../core/transactions.js";
import { screenView } from "../core/view-state.js";
import { createNotificationBell } from "./notification-bell.js";
import { createFilters, createSearch } from "./topbar-filters.js";

function overviewControls(view) {
  const search = createSearch(view);
  const period = createPeriodControl(view);
  const filters = createFilters(view);
  return { nodes: [search.node, period.pills, period.select, filters.node], dispose: () => [period, filters].forEach((part) => part.dispose()) };
}

function reportsControls(view) {
  const period = createPeriodControl(view);
  return { nodes: [period.pills, period.select], dispose: period.dispose };
}

const OFFSET_VARIABLE = "--topbar-offset";
const CONTROLS = { overview: overviewControls, reports: reportsControls };

export function createTopbar({ title, view: viewName, dated }) {
  const view = viewName ? screenView(viewName) : null;
  const controls = view ? CONTROLS[viewName](view) : { nodes: [], dispose: () => {} };
  const heading = h("div", { class: "topbar-heading" }, h("h1", { class: "topbar-title" }, title), dated ? h("span", { class: "topbar-subtitle" }, formatWeekdayDay(new Date(), VIENNA)) : null);
  const bell = createNotificationBell();
  const node = h("header", { class: "topbar" }, heading, ...controls.nodes, bell.node);

  const observer = new ResizeObserver(() => document.documentElement.style.setProperty(OFFSET_VARIABLE, `${node.offsetHeight}px`));
  observer.observe(node);

  function dispose() {
    observer.disconnect();
    controls.dispose();
    bell.dispose();
  }

  return { node, dispose };
}
