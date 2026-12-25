import { api } from "../api.js";
import { categoryLabel } from "../core/categories.js";
import { saveBlob } from "../core/download.js";
import { h } from "../core/escape.js";
import { formatMajor } from "../core/format.js";
import { t } from "../core/i18n.js";
import { notifyError } from "../core/notify.js";
import { toQuery } from "../core/query.js";
import { createSelect } from "../core/select.js";

const REPORTS_PATH = "/api/reports";
const TAGS_PATH = "/api/tags";

function money(value, currency) {
  return `${formatMajor(Number(value))} ${currency}`;
}

function total(label, value, tone) {
  return h("div", { class: "tag-total" }, h("span", { class: "field-label" }, label), h("strong", { class: tone }, value));
}

function categoryRow(item, currency) {
  const income = item.type === "INCOME";
  return h(
    "li",
    { class: "tag-category-row" },
    h("span", {}, categoryLabel(item.category)),
    h("span", { class: income ? "is-income" : "is-expense" }, `${income ? "+" : "-"}${money(item.amount, currency)}`),
  );
}

export function createTagReport(range) {
  let tag = null;
  let busy = false;
  let token = 0;
  const select = createSelect({
    searchable: true,
    clearable: true,
    placeholder: t("reports.tag_select"),
    onChange: (value) => {
      tag = value;
      load();
    },
  });
  const pdf = h("button", { class: "btn", type: "button", onClick: downloadPdf }, t("reports.download_pdf_tag"));
  const pdfWrap = h("span", { class: "action-wrap" }, pdf);
  const totals = h("div", { class: "tag-totals" });
  const list = h("ul", { class: "top-list" });
  const empty = h("p", { class: "bill-empty" }, t("reports.tag_choose"));
  const node = h("section", { class: "card top-card-panel tag-report" }, h("h2", { class: "card-title" }, t("reports.tag_report")), h("div", { class: "tag-report-head" }, select.node, pdfWrap), totals, list, empty);

  function updatePdf() {
    const { date_from, date_to } = range();
    const ready = Boolean(tag && date_from && date_to);
    pdf.disabled = !ready || busy;
    pdfWrap.title = tag && !(date_from && date_to) ? t("reports.disabled_hint") : "";
  }

  function show(report) {
    totals.replaceChildren(
      ...(report
        ? [
            total(t("metric.income"), money(report.income, report.currency), "is-income"),
            total(t("metric.expenses"), money(report.expense, report.currency), "is-expense"),
            total(t("metric.net"), money(report.net, report.currency), ""),
          ]
        : []),
    );
    list.replaceChildren(...(report?.categories ?? []).map((item) => categoryRow(item, report.currency)));
    empty.textContent = report && report.categories.length === 0 ? t("reports.empty") : t("reports.tag_choose");
    empty.hidden = Boolean(report) && report.categories.length > 0;
  }

  async function load() {
    const current = ++token;
    updatePdf();
    if (!tag) {
      show(null);
      return;
    }
    try {
      const report = await api.get(`${REPORTS_PATH}/tag?${toQuery({ ...range(), tag })}`);
      if (current === token) {
        show(report);
      }
    } catch (error) {
      notifyError(error);
    }
  }

  async function downloadPdf() {
    busy = true;
    updatePdf();
    try {
      const { date_from, date_to } = range();
      saveBlob(await api.blob(`${REPORTS_PATH}/pdf?${toQuery({ date_from, date_to, tag })}`), `report_${date_from}_${date_to}_${tag}.pdf`);
    } catch (error) {
      notifyError(error);
    } finally {
      busy = false;
      updatePdf();
    }
  }

  async function loadTags() {
    try {
      const names = (await api.get(TAGS_PATH)).map((item) => item.name);
      select.setItems(names.map((name) => ({ value: name, text: name })), tag);
    } catch (error) {
      notifyError(error);
    }
  }

  show(null);
  updatePdf();
  loadTags();
  return { node, refresh: load, dispose: select.dispose };
}
