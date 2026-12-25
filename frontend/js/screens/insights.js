import { api } from "../api.js";
import { openInfoDialog } from "../core/dialog.js";
import { h } from "../core/escape.js";
import { formatMonth } from "../core/format.js";
import { t } from "../core/i18n.js";
import { icon } from "../core/icons.js";
import { insightChip, insightIcon, insightSentence, insightTone } from "../core/insight-text.js";
import { notifyError } from "../core/notify.js";
import { createSelect } from "../core/select.js";
import { dragHandle } from "../core/sortable.js";

const INSIGHTS_PATH = "/api/insights";
const MONTH_CHOICES = 12;

function insightRow(insight, currency) {
  const tone = insightTone(insight);
  return h(
    "li",
    { class: "insight-row" },
    h("span", { class: `insight-icon ${tone}` }, icon(insightIcon(insight))),
    h("span", { class: "insight-text" }, insightSentence(insight, currency)),
    h("span", { class: `chip ${tone}` }, insightChip(insight, currency)),
  );
}

function insightList(items, currency) {
  if (items.length === 0) {
    return h("p", { class: "bill-empty" }, t("insight.empty"));
  }
  return h("ul", { class: "insight-list" }, ...items.map((insight) => insightRow(insight, currency)));
}

function monthChoices(latest) {
  const [year, month] = latest.split("-").map(Number);
  return Array.from({ length: MONTH_CHOICES }, (_, back) => {
    const index = year * 12 + month - 1 - back;
    const value = `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
    return { value, text: formatMonth(value) };
  });
}

async function openAll() {
  const body = h("div", { class: "insight-body" });
  const month = createSelect({ items: [], onChange: (value) => show(value) });
  async function show(value) {
    try {
      const result = await api.get(value ? `${INSIGHTS_PATH}?month=${value}` : INSIGHTS_PATH);
      if (!value) {
        month.setItems(monthChoices(result.month), result.month);
      }
      body.replaceChildren(insightList(result.items, result.currency));
    } catch (error) {
      notifyError(error);
    }
  }
  const content = h("div", { class: "insight-popup" }, h("div", { class: "form-field" }, h("span", { class: "field-label" }, t("insight.month")), month.node), body);
  openInfoDialog({ title: t("insight.title"), content, onClose: month.dispose });
  await show(null);
}

export function createInsights() {
  const list = h("div", { class: "insight-card-body" }, h("p", { class: "bill-empty" }, t("common.loading")));
  const node = h(
    "article",
    { class: "card insights", "data-id": "insights" },
    h("header", { class: "panel-head" }, h("h3", { class: "card-title" }, t("insight.title")), h("button", { class: "btn btn-ghost btn-small", type: "button", onClick: openAll }, t("insight.see_all")), dragHandle()),
    list,
  );

  function update(items, currency) {
    list.replaceChildren(insightList(items, currency));
  }

  return { node, update };
}
