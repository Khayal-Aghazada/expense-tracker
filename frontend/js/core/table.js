import { h } from "./escape.js";
import { checkbox } from "./field.js";
import { t } from "./i18n.js";
import { icon } from "./icons.js";

const PAGE_SIZE = 25;
const INTERACTIVE = "button, input, a, .row-actions";
const ASCENDING = "ascending";
const DESCENDING = "descending";

function compare(a, b) {
  if (typeof a === "number" && typeof b === "number") {
    return a - b;
  }
  return String(a ?? "").localeCompare(String(b ?? ""), undefined, { numeric: true });
}

export function createTable({ columns, className = "", pageSize = PAGE_SIZE, sort = null, selectable = false, empty, rowClass, onRowClick, onSelectionChange }) {
  const selected = new Set();
  const rowNodes = new Map();
  let rows = [];
  let sortKey = sort?.key ?? null;
  let direction = sort?.direction ?? ASCENDING;
  let page = 0;

  const headerCheck = selectable ? checkbox({ label: t("table.select_page"), onChange: togglePage }) : null;
  const headers = columns.map(headerCell);
  const head = h("thead", {}, h("tr", {}, selectable ? h("th", { class: "cell-select" }, headerCheck) : null, headers.map((header) => header.cell)));
  const body = h("tbody");
  const info = h("span", { class: "pager-info" });
  const pages = h("div", { class: "pager-pages" });
  const pager = h("div", { class: "pager" }, info, pages);
  const emptyHost = h("div", { class: "table-empty", hidden: true });
  const scroll = h("div", { class: "table-scroll" }, h("table", { class: "data-grid" }, head, body));
  const node = h("div", { class: `table-wrap ${className}`.trim() }, scroll, emptyHost, pager);

  function headerCell(column) {
    const sortable = column.sortable ?? Boolean(column.key);
    const cell = h("th", { class: column.align === "right" ? "is-right" : "", "aria-sort": "none" });
    if (sortable) {
      cell.append(h("button", { class: "sort-button", type: "button", onClick: () => sortBy(column) }, column.caption, icon("chevron")));
    } else {
      cell.append(column.caption);
    }
    return { cell, column, sortable };
  }

  function sortBy(column) {
    direction = sortKey === column.key && direction === ASCENDING ? DESCENDING : ASCENDING;
    sortKey = column.key;
    page = 0;
    draw();
  }

  function sorted() {
    const column = columns.find((item) => item.key === sortKey);
    if (!column) {
      return rows;
    }
    const read = column.value ?? ((row) => row[column.key]);
    const sign = direction === ASCENDING ? 1 : -1;
    return [...rows].sort((a, b) => sign * compare(read(a), read(b)));
  }

  function pageCount() {
    return Math.max(1, Math.ceil(rows.length / pageSize));
  }

  function pageRows() {
    return sorted().slice(page * pageSize, (page + 1) * pageSize);
  }

  function select(row, checked) {
    selected[checked ? "add" : "delete"](row.id);
  }

  function togglePage(checked) {
    pageRows().forEach((row) => select(row, checked));
    syncSelection();
  }

  function syncSelection() {
    let onPage = 0;
    for (const [id, { tr, check }] of rowNodes) {
      const isSelected = selected.has(id);
      tr.classList.toggle("is-selected", isSelected);
      check.checked = isSelected;
      onPage += isSelected ? 1 : 0;
    }
    if (headerCheck) {
      headerCheck.checked = onPage > 0 && onPage === rowNodes.size;
      headerCheck.indeterminate = onPage > 0 && onPage < rowNodes.size;
    }
    node.classList.toggle("has-selection", selected.size > 0);
    onSelectionChange?.([...selected]);
  }

  function rowNode(row) {
    const check = selectable
      ? checkbox({
          label: t("table.select_row"),
          onChange: (checked) => {
            select(row, checked);
            syncSelection();
          },
        })
      : null;
    const tr = h(
      "tr",
      { class: [onRowClick ? "is-clickable" : "", rowClass ? rowClass(row) : ""].filter(Boolean).join(" ") },
      selectable ? h("td", { class: "cell-select" }, check) : null,
      columns.map((column) => h("td", { class: column.align === "right" ? "is-right" : "" }, column.render ? column.render(row) : String(row[column.key] ?? ""))),
    );
    if (onRowClick) {
      tr.addEventListener("click", (event) => {
        if (!event.target.closest(INTERACTIVE)) {
          onRowClick(row);
        }
      });
    }
    rowNodes.set(row.id, { tr, check });
    return tr;
  }

  function goTo(target) {
    page = Math.min(Math.max(0, target), pageCount() - 1);
    draw();
  }

  function pagerButton(content, label, target, { disabled = false, current = false } = {}) {
    const button = h("button", { class: `pager-button${current ? " is-active" : ""}`, type: "button", "aria-label": label, disabled, onClick: () => goTo(target) }, content);
    if (current) {
      button.setAttribute("aria-current", "page");
    }
    return button;
  }

  function drawPager() {
    const last = pageCount() - 1;
    const numbers = [...new Set([0, page - 1, page, page + 1, last])].filter((value) => value >= 0 && value <= last);
    const buttons = [pagerButton(icon("previous"), t("table.previous_page"), page - 1, { disabled: page === 0 })];
    numbers.forEach((value, index) => {
      if (index > 0 && value - numbers[index - 1] > 1) {
        buttons.push(h("span", { class: "pager-gap" }, "…"));
      }
      buttons.push(pagerButton(String(value + 1), t("table.page", { number: value + 1 }), value, { current: value === page }));
    });
    buttons.push(pagerButton(icon("next"), t("table.next_page"), page + 1, { disabled: page === last }));
    info.textContent = t("table.range", { from: page * pageSize + 1, to: Math.min(rows.length, (page + 1) * pageSize), total: rows.length });
    pages.replaceChildren(...buttons);
  }

  function draw() {
    page = Math.min(page, pageCount() - 1);
    const isEmpty = rows.length === 0;
    scroll.hidden = isEmpty;
    pager.hidden = isEmpty;
    emptyHost.hidden = !isEmpty;
    emptyHost.replaceChildren(...(isEmpty && empty ? [empty()] : []));
    for (const { cell, column, sortable } of headers) {
      const state = sortable && column.key === sortKey ? direction : "none";
      cell.setAttribute("aria-sort", state);
      cell.classList.toggle("is-sorted", state !== "none");
      cell.classList.toggle("is-descending", state === DESCENDING);
    }
    rowNodes.clear();
    body.replaceChildren(...pageRows().map(rowNode));
    if (!isEmpty) {
      drawPager();
    }
    syncSelection();
  }

  return {
    node,
    setRows(next) {
      rows = next;
      const ids = new Set(rows.map((row) => row.id));
      [...selected].filter((id) => !ids.has(id)).forEach((id) => selected.delete(id));
      draw();
    },
    firstPage() {
      page = 0;
      draw();
    },
    selectedIds: () => [...selected],
    clearSelection() {
      selected.clear();
      syncSelection();
    },
  };
}
