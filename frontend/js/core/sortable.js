import { h } from "./escape.js";
import { t } from "./i18n.js";

const ITEM_SELECTOR = "[data-id]";
const HANDLE_SELECTOR = ".drag-handle";

export function dragHandle() {
  return h("button", { class: "drag-handle", type: "button", title: t("sortable.drag"), "aria-label": t("sortable.drag") }, "⋮⋮");
}

function readOrder(key) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? [];
  } catch {
    return [];
  }
}

function writeOrder(key, ids) {
  try {
    localStorage.setItem(key, JSON.stringify(ids));
  } catch {
    return;
  }
}

export function sortable(container, key, onChange) {
  const items = () => [...container.children];
  const saved = key ? readOrder(key) : [];
  const rank = (item) => {
    const index = saved.indexOf(item.dataset.id);
    return index < 0 ? saved.length : index;
  };
  let dragged = null;

  function hoveredItem(event) {
    dragged.style.pointerEvents = "none";
    const target = document.elementFromPoint(event.clientX, event.clientY)?.closest(ITEM_SELECTOR);
    dragged.style.pointerEvents = "";
    return target?.parentElement === container ? target : null;
  }

  function onMove(event) {
    const target = hoveredItem(event);
    if (!target || target === dragged) {
      return;
    }
    const order = items();
    target[order.indexOf(dragged) < order.indexOf(target) ? "after" : "before"](dragged);
  }

  function finish() {
    document.removeEventListener("pointermove", onMove);
    document.removeEventListener("pointerup", finish);
    document.removeEventListener("pointercancel", finish);
    dragged.classList.remove("is-dragging");
    dragged = null;
    const ids = items().map((item) => item.dataset.id);
    if (key) {
      writeOrder(key, ids);
    }
    onChange?.(ids);
  }

  container.append(...items().sort((a, b) => rank(a) - rank(b)));

  container.addEventListener("pointerdown", (event) => {
    const item = event.target.closest(HANDLE_SELECTOR)?.closest(ITEM_SELECTOR);
    if (!item || item.parentElement !== container || event.button !== 0) {
      return;
    }
    event.preventDefault();
    dragged = item;
    item.classList.add("is-dragging");
    document.addEventListener("pointermove", onMove);
    document.addEventListener("pointerup", finish);
    document.addEventListener("pointercancel", finish);
  });
}
