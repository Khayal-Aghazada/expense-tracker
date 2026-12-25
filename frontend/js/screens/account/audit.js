import { api } from "../../api.js";
import { formatVienna } from "../../core/datetime.js";
import { h } from "../../core/escape.js";
import { t } from "../../core/i18n.js";
import { card, loadInto } from "../../core/section.js";

const AUDIT_PATH = "/api/account/audit";
const PAGE_SIZE = 10;
const MISSING = "—";

function eventName(event) {
  const key = `audit.event.${event}`;
  const name = t(key);
  return name === key ? event.replace(/_/g, " ").replace(/^./, (letter) => letter.toUpperCase()) : name;
}

export function render() {
  let page = 0;
  const body = h("div", { class: "audit-body" });
  const previous = h("button", { class: "btn btn-ghost btn-small", type: "button", onClick: () => go(-1) }, t("common.previous"));
  const next = h("button", { class: "btn btn-ghost btn-small", type: "button", onClick: () => go(1) }, t("common.next"));
  const position = h("span", { class: "muted" });
  const root = card(t("audit.title"), body, h("div", { class: "form-actions" }, position, previous, next));

  function buildTable(entries) {
    const rows = entries.slice(0, PAGE_SIZE);
    next.disabled = entries.length <= PAGE_SIZE;
    if (rows.length === 0) {
      return h("p", { class: "muted" }, t("audit.empty"));
    }
    return h(
      "table",
      { class: "data-table" },
      h("thead", {}, h("tr", {}, h("th", {}, t("audit.time")), h("th", {}, t("audit.event")), h("th", {}, t("audit.ip")))),
      h("tbody", {}, rows.map((entry) => h("tr", {}, h("td", {}, formatVienna(entry.created_at)), h("td", {}, eventName(entry.event)), h("td", {}, entry.ip ?? MISSING)))),
    );
  }

  async function go(step) {
    page += step;
    previous.disabled = page === 0;
    next.disabled = true;
    position.textContent = t("table.page", { number: page + 1 });
    await loadInto(body, () => api.get(`${AUDIT_PATH}?offset=${page * PAGE_SIZE}&limit=${PAGE_SIZE + 1}`), buildTable);
  }

  go(0);
  return root;
}
