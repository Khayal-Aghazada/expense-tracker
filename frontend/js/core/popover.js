import { h } from "./escape.js";

const GAP = 8;
const MARGIN = 12;
const SHEET_QUERY = window.matchMedia("(max-width: 767px)");
const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
const NESTED_LAYER = ".select-list";
let active = null;

function clamp(value, low, high) {
  return Math.max(low, Math.min(value, high));
}

export function closePopover() {
  active?.close();
}

export function createPopover({ anchor, content, label, direction = "down", align = "end", sheet = false, onClose = () => {} }) {
  const panel = h("div", { class: "popover", role: "dialog", "aria-label": label, tabindex: "-1" }, content);
  const backdrop = h("div", { class: "popover-backdrop" });
  const anchorNode = () => (typeof anchor === "function" ? anchor() : anchor);
  const api = { panel, open, close, toggle, isOpen: () => active === api, dispose: close };

  function asSheet() {
    return sheet && SHEET_QUERY.matches;
  }

  function place() {
    panel.classList.toggle("is-sheet", asSheet());
    backdrop.hidden = !asSheet();
    for (const side of ["top", "bottom", "left", "maxHeight"]) {
      panel.style[side] = "";
    }
    if (asSheet()) {
      return;
    }
    const rect = anchorNode().getBoundingClientRect();
    const room = { down: window.innerHeight - rect.bottom - GAP - MARGIN, up: rect.top - GAP - MARGIN };
    const other = direction === "down" ? "up" : "down";
    const side = room[direction] >= panel.offsetHeight || room[direction] >= room[other] ? direction : other;
    const left = align === "end" ? rect.right - panel.offsetWidth : rect.left;
    panel.style.left = `${clamp(left, MARGIN, document.documentElement.clientWidth - panel.offsetWidth - MARGIN)}px`;
    panel.style.maxHeight = `${Math.max(room[side], 0)}px`;
    if (side === "down") {
      panel.style.top = `${rect.bottom + GAP}px`;
    } else {
      panel.style.bottom = `${window.innerHeight - rect.top + GAP}px`;
    }
  }

  function onPointerDown(event) {
    const inside = panel.contains(event.target) || anchorNode().contains(event.target) || event.target.closest(NESTED_LAYER);
    if (!inside) {
      close();
    }
  }

  function trapTab(event) {
    const items = [...panel.querySelectorAll(FOCUSABLE)].filter((item) => item.offsetParent !== null);
    if (items.length === 0) {
      event.preventDefault();
      return;
    }
    const first = items[0];
    const last = items[items.length - 1];
    const outside = !panel.contains(document.activeElement) || document.activeElement === panel;
    if (event.shiftKey && (outside || document.activeElement === first)) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (outside || document.activeElement === last)) {
      event.preventDefault();
      first.focus();
    }
  }

  function onKeyDown(event) {
    if (event.key === "Escape") {
      close(true);
    } else if (event.key === "Tab" && !event.target.closest?.(NESTED_LAYER)) {
      trapTab(event);
    }
  }

  function open() {
    if (active === api) {
      return;
    }
    active?.close();
    active = api;
    anchorNode().setAttribute("aria-expanded", "true");
    document.body.append(backdrop, panel);
    place();
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    window.addEventListener("resize", place);
    (panel.querySelector(FOCUSABLE) ?? panel).focus({ preventScroll: true });
  }

  function close(refocus = false) {
    if (active !== api) {
      return;
    }
    active = null;
    anchorNode().setAttribute("aria-expanded", "false");
    panel.remove();
    backdrop.remove();
    document.removeEventListener("pointerdown", onPointerDown);
    document.removeEventListener("keydown", onKeyDown);
    window.removeEventListener("resize", place);
    if (refocus === true) {
      anchorNode().focus();
    }
    onClose();
  }

  function toggle() {
    return active === api ? close(true) : open();
  }

  backdrop.hidden = true;
  return api;
}
