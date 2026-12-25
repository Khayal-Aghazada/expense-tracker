import { setActions } from "../core/actions.js";
import { api } from "../api.js";
import { confirmDialog } from "../core/dialog.js";
import { h, mount } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { formatDay, formatMajor } from "../core/format.js";
import { iconButton } from "../core/icon-button.js";
import { notifyError } from "../core/notify.js";
import { viennaNow } from "../core/transactions.js";
import { openGoalForm } from "./goal-form.js";

const GOALS_PATH = "/api/goals";
const DAY_LENGTH = 10;
const PERCENT = 100;
const PLACEHOLDER = "—";

function progressOf(goal) {
  return Math.min(PERCENT, Math.round((Number(goal.have) / Number(goal.needed)) * PERCENT));
}

function money(value, currency) {
  return `${formatMajor(Number(value))} ${currency}`;
}

function summaryCard(label) {
  const amount = h("div", { class: "metric-value" }, PLACEHOLDER);
  return {
    node: h("article", { class: "card metric" }, h("div", { class: "card-title" }, label), amount),
    update: (total, currency) => amount.replaceChildren(formatMajor(Number(total)), h("span", { class: "metric-currency" }, currency)),
  };
}

function openGoals(goals) {
  return goals.filter((goal) => !goal.achieved).sort((a, b) => a.target_date.localeCompare(b.target_date));
}

function stat(label, value) {
  return h("div", { class: "totals-stat" }, h("span", { class: "totals-caption" }, label), h("strong", {}, value));
}

function goalMeter(goal, progress, overdue, { selected, onSelect }) {
  const fill = h("div", { class: "goal-meter-fill" });
  const row = h(
    "div",
    { class: `goal-meter${overdue ? " is-overdue" : ""}${selected ? " is-selected" : ""}`, role: "option", tabindex: "0", "aria-selected": selected ? "true" : "false", "aria-label": t("goals.summary", { title: goal.title, have: money(goal.have, goal.currency), needed: money(goal.needed, goal.currency) }) },
    h(
      "div",
      { class: "goal-meter-head" },
      h("span", { class: "goal-meter-title" }, goal.title),
      h("span", { class: "goal-meter-amounts" }, h("strong", {}, formatMajor(Number(goal.have))), ` / ${money(goal.needed, goal.currency)}`),
    ),
    h("div", { class: "goal-meter-bar" }, h("div", { class: "goal-meter-track" }, fill), h("span", { class: "goal-meter-percent" }, `${progress}%`)),
    h("div", { class: "goal-meter-foot" }, overdue ? t("goals.overdue_label") : `${t("goals.target")} ${formatDay(goal.target_date)}`),
  );
  row.addEventListener("click", onSelect);
  row.addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      onSelect();
    }
  });
  return { row, fill };
}

export function render(container) {
  const totals = {
    needed: summaryCard(t("goals.total_needed")),
    saved: summaryCard(t("goals.total_saved")),
    remaining: summaryCard(t("goals.total_remaining")),
  };
  const list = h("tbody");
  const table = h(
    "table",
    { class: "goal-table" },
    h("thead", {}, h("tr", {}, ["goal.title", "goals.added", "goals.target", "goal.needed", "goal.have", "goals.progress", "common.comment", "goals.end_date", ""].map((caption) => h("th", {}, caption && t(caption))))),
    list,
  );
  const meters = h("div", { class: "goal-meters", role: "listbox", "aria-label": t("goals.open") });
  const noOpen = h("div", { class: "chart-empty", hidden: true }, t("goals.no_open"));
  const chartBody = h("div", { class: "goals-chart-body" }, meters, noOpen);
  const totalRemaining = h("div", { class: "goals-total-line" }, PLACEHOLDER);
  const stripTitle = h("h4", { class: "goal-strip-title" });
  const barFill = h("div", { class: "progress-fill" });
  const stripStats = h("div", { class: "goal-strip-stats" });
  const strip = h("div", { class: "goal-strip" }, stripTitle, h("div", { class: "progress-bar" }, barFill), stripStats);
  const chartCard = h("article", { class: "card goals-chart" }, h("header", { class: "goals-chart-head" }, h("h3", { class: "card-title" }, t("goals.open")), totalRemaining), chartBody, strip);
  const body = h("div", { class: "goals-body" });
  let goals = [];
  let meterNodes = [];
  let selectedId = null;
  let animated = false;

  function selected() {
    return goals.find((goal) => goal.id === selectedId) ?? goals.find((goal) => !goal.achieved) ?? null;
  }

  function select(id) {
    selectedId = id;
    renderRows();
    renderDetail();
  }

  function renderChart() {
    const today = viennaNow().slice(0, DAY_LENGTH);
    const open = openGoals(goals);
    const nodes = open.map((goal) => goalMeter(goal, progressOf(goal), goal.target_date < today, { selected: goal.id === selectedId, onSelect: () => select(goal.id) }));
    meterNodes = nodes.map((node, index) => ({ id: open[index].id, row: node.row }));
    meters.replaceChildren(...nodes.map((node) => node.row));
    chartBody.classList.toggle("is-empty", open.length === 0);
    noOpen.hidden = open.length > 0;
    nodes.forEach((node, index) => {
      node.fill.style.width = animated ? `${progressOf(open[index])}%` : "0";
    });
    if (!animated) {
      animated = true;
      requestAnimationFrame(() => requestAnimationFrame(() => nodes.forEach((node, index) => (node.fill.style.width = `${progressOf(open[index])}%`))));
    }
  }

  function renderDetail() {
    const goal = selected();
    selectedId = goal?.id ?? null;
    strip.hidden = goal === null;
    meterNodes.forEach(({ id, row }) => {
      row.classList.toggle("is-selected", id === selectedId);
      row.setAttribute("aria-selected", id === selectedId ? "true" : "false");
    });
    if (!goal) {
      return;
    }
    const remaining = Math.max(Number(goal.needed) - Number(goal.have), 0);
    stripTitle.textContent = goal.title;
    barFill.style.width = `${progressOf(goal)}%`;
    stripStats.replaceChildren(
      stat(t("goals.saved"), money(goal.have, goal.currency)),
      stat(t("goals.remaining"), money(remaining, goal.currency)),
      stat(t("goal.target_date"), formatDay(goal.target_date)),
    );
  }

  function renderTotals(summary) {
    totals.needed.update(summary.needed, summary.currency);
    totals.saved.update(summary.saved, summary.currency);
    totals.remaining.update(summary.remaining, summary.currency);
    totalRemaining.replaceChildren(`${t("goals.total_remaining")} `, h("strong", {}, money(summary.remaining, summary.currency)));
  }

  async function perform(action) {
    try {
      await action();
      await load();
    } catch (error) {
      notifyError(error);
    }
  }

  async function confirmThen(message, title, action) {
    if (await confirmDialog(message, title)) {
      await perform(action);
    }
  }

  function openForm(goal) {
    openGoalForm({
      goal,
      onSubmit: async (payload) => {
        const saved = await (goal ? api.put(`${GOALS_PATH}/${goal.id}`, payload) : api.post(GOALS_PATH, payload));
        selectedId = saved.id;
        await load();
      },
    });
  }

  function goalRow(goal, today) {
    const overdue = !goal.achieved && goal.target_date < today;
    const row = h(
      "tr",
      { class: `goal-row${goal.achieved ? " is-achieved" : ""}${goal.id === selectedId ? " is-selected" : ""}`, "data-entity": `goal:${goal.id}` },
      h("td", { class: "goal-title" }, goal.title, goal.achieved ? h("span", { class: "chip is-paid" }, t("goals.achieved")) : null),
      h("td", {}, formatDay(goal.added_date)),
      h("td", { class: overdue ? "is-expense" : "" }, formatDay(goal.target_date)),
      h("td", { class: "num" }, money(goal.needed, goal.currency)),
      h("td", { class: "num" }, money(goal.have, goal.currency)),
      h("td", { class: "num" }, `${progressOf(goal)}%`),
      h("td", { class: "goal-comment" }, goal.comments ?? ""),
      h("td", {}, goal.end_date ? formatDay(goal.end_date) : ""),
      h(
        "td",
        {},
        h(
          "div",
          { class: "row-actions" },
          goal.achieved ? null : iconButton("check", t("goals.achieve"), () => confirmThen(t("goals.confirm_achieve", { title: goal.title }), t("goals.confirm_achieve_title"), () => api.post(`${GOALS_PATH}/${goal.id}/achieve`))),
          goal.achieved ? null : iconButton("edit", t("common.edit"), () => openForm(goal)),
          iconButton("trash", t("common.delete"), () => confirmThen(t("common.confirm_delete_item", { title: goal.title }), t("common.confirm_delete"), () => api.del(`${GOALS_PATH}/${goal.id}`)), "is-danger"),
        ),
      ),
    );
    row.addEventListener("click", (event) => {
      if (!event.target.closest(".row-actions")) {
        select(goal.id);
      }
    });
    return row;
  }

  function renderRows() {
    const today = viennaNow().slice(0, DAY_LENGTH);
    list.replaceChildren(...goals.map((goal) => goalRow(goal, today)));
  }

  function emptyState() {
    return h("div", { class: "card empty-state" }, h("p", {}, t("goals.empty")), h("button", { class: "btn", type: "button", onClick: () => openForm(null) }, t("goal.add")));
  }

  async function load() {
    try {
      const [loaded, summary] = await Promise.all([api.get(GOALS_PATH), api.get(`${GOALS_PATH}/totals`)]);
      goals = loaded;
      renderTotals(summary);
    } catch (error) {
      notifyError(error);
      return;
    }
    renderRows();
    renderChart();
    renderDetail();
    body.hidden = goals.length === 0;
    empty.hidden = goals.length > 0;
  }

  const empty = emptyState();
  empty.hidden = true;
  body.append(chartCard, h("div", { class: "card table-card" }, table));

  mount(
    container,
    h("div", { class: "goal-summary" }, Object.values(totals).map((card) => card.node)),
    body,
    empty,
  );
  setActions({ primary: { label: t("goal.add"), icon: "plus", onClick: () => openForm(null) } });
  load();
}
