import { api } from "../api.js";
import { setActions } from "../core/actions.js";
import { categoryLabel } from "../core/categories.js";
import { h, mount } from "../core/escape.js";
import { formatDay, formatMajor, formatMonth, formatWeekday, formatWhole } from "../core/format.js";
import { t } from "../core/i18n.js";
import { iconButton } from "../core/icon-button.js";
import { notifyError } from "../core/notify.js";
import { toRow, viennaNow } from "../core/transactions.js";
import { billPayActions } from "./recurring-pay.js";
import { openTransactionForm } from "./transaction-form.js";

const CALENDAR_PATH = "/api/calendar";
const CARDS_PATH = "/api/cards";
const TRANSACTIONS_PATH = "/api/transactions";
const DAYS_PER_WEEK = 7;
const DAY_LENGTH = 10;
const MONTH_LENGTH = 7;
const TIME_START = 11;
const TIME_END = 16;
const WEEKDAY_LETTERS = 3;
const MAX_MARKS = 3;
const KEY_STEPS = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -DAYS_PER_WEEK, ArrowDown: DAYS_PER_WEEK };
const MS_PER_DAY = 86400000;

function today() {
  return viennaNow().slice(0, DAY_LENGTH);
}

function shiftMonth(month, delta) {
  const [year, index] = month.split("-").map(Number);
  return new Date(Date.UTC(year, index - 1 + delta, 1)).toISOString().slice(0, MONTH_LENGTH);
}

function shiftDay(day, delta) {
  return new Date(Date.parse(`${day}T00:00:00Z`) + delta * MS_PER_DAY).toISOString().slice(0, DAY_LENGTH);
}

function gridDays(month) {
  const first = Date.parse(`${month}-01T00:00:00Z`);
  const offset = (new Date(first).getUTCDay() + DAYS_PER_WEEK - 1) % DAYS_PER_WEEK;
  const length = Date.parse(`${shiftMonth(month, 1)}-01T00:00:00Z`) - first;
  const weeks = Math.ceil((offset + length / MS_PER_DAY) / DAYS_PER_WEEK);
  return Array.from({ length: weeks * DAYS_PER_WEEK }, (_, index) => new Date(first + (index - offset) * MS_PER_DAY).toISOString().slice(0, DAY_LENGTH));
}

function marksOf(entry) {
  return [
    ...entry.bills.map((bill) => ({ tone: bill.paid ? "is-paid" : "is-bill", text: bill.title })),
    ...entry.goals.map((goal) => ({ tone: "is-goal", text: goal.title })),
    ...entry.debts.map((debt) => ({ tone: "is-debt", text: debt.person })),
  ];
}

function amountLine(value, sign, tone) {
  return Number(value) > 0 ? h("span", { class: tone }, `${sign}${formatWhole(Number(value))}`) : null;
}

function stat(label, value, currency, tone) {
  return h("span", { class: "totals-stat" }, h("span", { class: "totals-caption" }, label), h("strong", { class: tone }, `${formatMajor(Number(value))} ${currency}`));
}

export function render(container) {
  let month = today().slice(0, MONTH_LENGTH);
  let data = null;
  let selected = null;
  let focused = today();
  let token = 0;

  const title = h("h2", { class: "cal-title" });
  const totals = h("div", { class: "cal-totals" });
  const grid = h("div", { class: "cal-grid", role: "grid" });
  const weekdays = h("div", { class: "cal-weekdays", "aria-hidden": "true" }, Array.from({ length: DAYS_PER_WEEK }, (_, index) => h("span", {}, formatWeekday(index).slice(0, WEEKDAY_LETTERS))));
  const panel = h("aside", { class: "cal-panel", role: "dialog", hidden: true });
  const root = h("div", { class: "calendar" });

  const head = h(
    "div",
    { class: "cal-head" },
    title,
    iconButton("previous", t("calendar.previous"), () => goTo(shiftMonth(month, -1))),
    h("button", { class: "btn btn-ghost btn-small", type: "button", onClick: () => goTo(today().slice(0, MONTH_LENGTH), today()) }, t("calendar.today")),
    iconButton("next", t("calendar.next"), () => goTo(shiftMonth(month, 1))),
  );

  function cellOf(day) {
    return grid.querySelector(`[data-date="${day}"]`);
  }

  function focusDay(day) {
    focused = day;
    grid.querySelectorAll(".cal-cell").forEach((cell) => {
      cell.tabIndex = cell.dataset.date === focused ? 0 : -1;
    });
    cellOf(day)?.focus();
  }

  function markSelected() {
    grid.querySelectorAll(".cal-cell").forEach((cell) => cell.classList.toggle("is-selected", cell.dataset.date === selected));
  }

  function cell(day, entry, maxExpense) {
    if (!day.startsWith(month)) {
      return h("span", { class: "cal-cell is-outside" }, h("span", { class: "cal-num" }, String(Number(day.slice(8)))));
    }
    const marks = marksOf(entry);
    const expense = Number(entry.expense);
    const node = h(
      "button",
      {
        class: `cal-cell${day === today() ? " is-today" : ""}`,
        type: "button",
        "data-date": day,
        tabindex: day === focused ? "0" : "-1",
        "aria-label": `${formatDay(day)}${marks.length > 0 ? `: ${marks.map((mark) => mark.text).join(", ")}` : ""}`,
        onClick: () => openDay(day),
      },
      h("span", { class: "cal-num" }, String(Number(day.slice(8)))),
      h("span", { class: "cal-amounts" }, amountLine(entry.expense, "-", "cal-expense"), amountLine(entry.income, "+", "cal-income")),
      h("span", { class: "cal-marks" }, marks.slice(0, MAX_MARKS).map((mark) => h("span", { class: `cal-mark ${mark.tone}`, title: mark.text }, h("span", { class: "cal-mark-text" }, mark.text)))),
    );
    node.style.setProperty("--heat", maxExpense > 0 ? String(expense / maxExpense) : "0");
    return node;
  }

  function draw() {
    title.textContent = formatMonth(month);
    const entries = new Map(data.days.map((entry) => [entry.date, entry]));
    const maxExpense = Math.max(0, ...data.days.map((entry) => Number(entry.expense)));
    if (!focused.startsWith(month)) {
      focused = `${month}-01`;
    }
    grid.replaceChildren(...gridDays(month).map((day) => cell(day, entries.get(day), maxExpense)));
    const { summary, currency } = data;
    totals.replaceChildren(
      stat(t("type.income"), summary.income, currency, "is-income"),
      stat(t("type.expense"), summary.expenses, currency, "is-expense"),
      stat(t("metric.net"), summary.net, currency, Number(summary.net) < 0 ? "is-expense" : "is-income"),
    );
    markSelected();
  }

  async function loadMonth() {
    const current = ++token;
    try {
      const result = await api.get(`${CALENDAR_PATH}?month=${month}`);
      if (current === token) {
        data = result;
        draw();
      }
    } catch (error) {
      notifyError(error);
    }
  }

  async function reload() {
    await Promise.all([loadMonth(), selected ? loadDay(selected) : null]);
  }

  async function goTo(next, day = null) {
    month = next;
    closePanel();
    focused = day ?? `${next}-01`;
    await loadMonth();
    if (day) {
      focusDay(day);
    }
  }

  async function openForm(transaction, date) {
    try {
      const cards = await api.get(CARDS_PATH);
      openTransactionForm({
        transaction,
        cards,
        date,
        onSubmit: async (payload) => {
          await (transaction ? api.put(`${TRANSACTIONS_PATH}/${transaction.id}`, payload) : api.post(TRANSACTIONS_PATH, payload));
          await reload();
        },
      });
    } catch (error) {
      notifyError(error);
    }
  }

  function section(label, rows) {
    return rows.length > 0 ? h("section", { class: "cal-section" }, h("h4", { class: "cal-section-title" }, label), ...rows) : null;
  }

  function transactionRow(transaction) {
    const income = transaction.type === "INCOME";
    return h(
      "button",
      { class: "cal-item", type: "button", onClick: () => openForm(toRow(transaction), selected) },
      h("span", { class: "cal-item-time" }, transaction.occurred_at.slice(TIME_START, TIME_END)),
      h("span", { class: "cal-item-main" }, categoryLabel(transaction.category), transaction.comments ? h("small", {}, transaction.comments) : null),
      h("span", { class: income ? "is-income" : "is-expense" }, `${income ? "+" : "-"}${formatMajor(Number(transaction.amount))} ${transaction.currency}`),
    );
  }

  function billRow(bill) {
    const refresh = () => reload();
    return h(
      "div",
      { class: `cal-item${bill.paid ? " is-muted" : ""}` },
      h("span", { class: "cal-item-main" }, bill.title, h("small", {}, `${formatMajor(Number(bill.amount))} ${bill.currency}`)),
      bill.paid ? h("span", { class: "chip is-paid" }, t("recurring.paid")) : null,
      bill.payable ? billPayActions(bill, { onPaid: refresh, onTransaction: refresh }) : null,
    );
  }

  function goalRow(goal) {
    const mark = t(goal.mark === "ended" ? "calendar.goal_ended" : "calendar.goal_target");
    return h("div", { class: "cal-item" }, h("span", { class: "cal-item-main" }, goal.title, h("small", {}, `${mark} · ${formatMajor(Number(goal.have))} / ${formatMajor(Number(goal.needed))} ${goal.currency}`)));
  }

  function debtRow(debt) {
    const direction = t(debt.direction === "I_OWE" ? "debts.i_owe" : "debts.owed_to_me");
    return h("div", { class: "cal-item" }, h("span", { class: "cal-item-main" }, debt.person, h("small", {}, direction)), h("span", {}, `${formatMajor(Number(debt.remaining))} ${debt.currency}`));
  }

  function drawPanel(detail) {
    const rows = [
      section(t("calendar.transactions"), detail.transactions.map(transactionRow)),
      section(t("calendar.bills"), detail.bills.map(billRow)),
      section(t("calendar.goals"), detail.goals.map(goalRow)),
      section(t("calendar.debts"), detail.debts.map(debtRow)),
    ].filter(Boolean);
    panel.replaceChildren(
      h("header", { class: "cal-panel-head" }, h("h3", { class: "card-title" }, formatDay(detail.date)), iconButton("close", t("common.close"), closePanel)),
      h("button", { class: "btn", type: "button", onClick: () => openForm(null, detail.date) }, t("transaction.add")),
      ...(rows.length > 0 ? rows : [h("p", { class: "bill-empty" }, t("calendar.nothing"))]),
    );
    panel.setAttribute("aria-label", formatDay(detail.date));
  }

  async function loadDay(day) {
    try {
      const detail = await api.get(`${CALENDAR_PATH}/day?date=${day}`);
      if (selected === day) {
        drawPanel(detail);
      }
    } catch (error) {
      notifyError(error);
    }
  }

  async function openDay(day) {
    selected = day;
    focused = day;
    markSelected();
    panel.hidden = false;
    root.classList.add("has-panel");
    await loadDay(day);
  }

  function closePanel() {
    const previous = selected;
    selected = null;
    panel.hidden = true;
    root.classList.remove("has-panel");
    markSelected();
    if (previous && cellOf(previous)) {
      focusDay(previous);
    }
  }

  grid.addEventListener("focusin", (event) => {
    focused = event.target.dataset.date ?? focused;
  });

  grid.addEventListener("keydown", (event) => {
    const step = KEY_STEPS[event.key];
    const next = step === undefined ? null : shiftDay(focused, step);
    if (next === null) {
      return;
    }
    event.preventDefault();
    if (next.startsWith(month)) {
      focusDay(next);
    }
  });

  function onEscape(event) {
    const inside = panel.contains(document.activeElement) || grid.contains(document.activeElement);
    if (event.key === "Escape" && selected && inside) {
      closePanel();
    }
  }

  document.addEventListener("keydown", onEscape);
  root.append(head, totals, h("section", { class: "card cal-card" }, weekdays, grid), panel);
  mount(container, root);
  setActions({ primary: { label: t("transaction.add"), icon: "plus", onClick: () => openForm(null, selected ?? today()) } });
  loadMonth();

  return () => document.removeEventListener("keydown", onEscape);
}
