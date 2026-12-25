import { api } from "../api.js";
import { h, mount } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { categoryLabel } from "../core/categories.js";
import { saveBlob } from "../core/download.js";
import { formatDay, formatMajor } from "../core/format.js";
import { notifyError, notifySuccess } from "../core/notify.js";
import { periodRange } from "../core/period.js";
import { toQuery } from "../core/query.js";
import { state } from "../core/state.js";
import { screenView } from "../core/view-state.js";
import { createTagReport } from "./report-tag.js";

const REPORTS_PATH = "/api/reports";
const REFRESH_DELAY = 50;

function debounce(callback, delay) {
  let timer = null;
  return () => {
    clearTimeout(timer);
    timer = setTimeout(callback, delay);
  };
}

function topRow(item, tone, sign, currency) {
  return h(
    "li",
    { class: "top-row" },
    h("span", { class: "top-date" }, formatDay(item.occurred_at.slice(0, 10))),
    h("span", { class: "top-main" }, categoryLabel(item.category), h("span", { class: "top-card" }, item.card_label)),
    h("span", { class: `top-amount ${tone}` }, `${sign}${formatMajor(Number(item.converted_amount))} ${currency}`),
  );
}

function topCard(title) {
  const list = h("ul", { class: "top-list" });
  const empty = h("p", { class: "bill-empty" }, t("reports.empty"));
  const node = h("section", { class: "card top-card-panel" }, h("h2", { class: "card-title" }, title), list, empty);
  return {
    node,
    fill(items, tone, sign, currency) {
      list.replaceChildren(...items.map((item) => topRow(item, tone, sign, currency)));
      empty.hidden = items.length > 0;
    },
  };
}

export function render(container) {
  const view = screenView("reports");
  const expenses = topCard(t("reports.top_expenses"));
  const earnings = topCard(t("reports.top_earnings"));
  let busy = false;

  const range = () => periodRange(view.get().period);
  const tagReport = createTagReport(range);

  async function loadTop() {
    try {
      const top = await api.get(`${REPORTS_PATH}/top?${toQuery(range())}`);
      expenses.fill(top.expenses, "is-expense", "-", top.currency);
      earnings.fill(top.earnings, "is-income", "+", top.currency);
    } catch (error) {
      notifyError(error);
    }
  }

  const refreshTop = debounce(loadTop, REFRESH_DELAY);

  const pdfButton = h("button", { class: "btn", type: "button", onClick: downloadPdf }, t("reports.download_pdf"));
  const emailButton = h("button", { class: "btn btn-ghost", type: "button", onClick: sendEmail }, t("reports.email"));
  const pdfWrap = h("span", { class: "action-wrap" }, pdfButton);
  const emailWrap = h("span", { class: "action-wrap" }, emailButton);

  function updateButtons() {
    const { date_from, date_to } = range();
    const ready = Boolean(date_from && date_to);
    for (const [wrap, button] of [[pdfWrap, pdfButton], [emailWrap, emailButton]]) {
      button.disabled = !ready || busy;
      wrap.title = ready ? "" : t("reports.disabled_hint");
    }
  }

  function sync() {
    updateButtons();
    refreshTop();
    tagReport.refresh();
  }

  async function run(action) {
    busy = true;
    pdfButton.disabled = true;
    emailButton.disabled = true;
    try {
      await action();
    } catch (error) {
      notifyError(error);
    } finally {
      busy = false;
      pdfButton.textContent = t("reports.download_pdf");
      updateButtons();
    }
  }

  function downloadPdf() {
    return run(async () => {
      pdfButton.textContent = t("reports.generating");
      const blob = await api.blob(`${REPORTS_PATH}/pdf?${toQuery(range())}`);
      const { date_from, date_to } = range();
      saveBlob(blob, `report_${date_from}_${date_to}.pdf`);
    });
  }

  function sendEmail() {
    return run(async () => {
      await api.post(`${REPORTS_PATH}/email`, range());
      notifySuccess(t("reports.queued", { email: state.user.email }));
    });
  }

  mount(container, h("div", { class: "top-grid" }, expenses.node, earnings.node), tagReport.node, h("div", { class: "page-actions" }, emailWrap, pdfWrap));
  const unsubscribe = view.subscribe(sync);
  sync();

  return () => {
    unsubscribe();
    tagReport.dispose();
  };
}
