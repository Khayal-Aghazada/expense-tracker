import { h } from "./escape.js";
import { t } from "./i18n.js";
import { icon } from "./icons.js";

const GAP = 6;
const MAX_LIST_HEIGHT = 280;

function normalize(item) {
  return typeof item === "object" ? item : { value: item, text: item };
}

export function createSelect({ items = [], value = null, placeholder = "", searchable = false, clearable = false, renderOption = (option) => option.text, onChange = () => {} }) {
  let options = items.map(normalize);
  let current = value;
  let visible = options;
  let active = 0;
  let isOpen = false;

  const text = h("span", { class: "select-text" });
  const trigger = h("button", { class: "pill-input select-trigger", type: "button", "aria-haspopup": "listbox", "aria-expanded": "false", onClick: () => (isOpen ? close() : open()) }, text, icon("chevron"));
  const clear = clearable ? h("button", { class: "select-clear", type: "button", "aria-label": t("select.clear"), onClick: () => pick(null) }, icon("close")) : null;
  const search = searchable ? h("input", { class: "pill-input select-search", type: "text", placeholder: t("select.search"), autocomplete: "off" }) : null;
  const list = h("ul", { class: "select-options", role: "listbox", tabindex: "-1" });
  const popup = h("div", { class: "select-list" }, search, list);
  const node = h("div", { class: "select" }, trigger, clear);

  function renderValue() {
    const selected = options.find((option) => option.value === current);
    text.replaceChildren(selected ? renderOption(selected) : placeholder);
    text.classList.toggle("is-placeholder", !selected);
    if (clear) {
      clear.hidden = !selected;
    }
  }

  function renderOptions() {
    const query = search?.value.trim().toLowerCase() ?? "";
    visible = options.filter((option) => String(option.text).toLowerCase().includes(query));
    active = Math.max(0, visible.findIndex((option) => option.value === current));
    list.replaceChildren(...visible.map((option, index) => optionNode(option, index)));
    if (visible.length === 0) {
      list.append(h("li", { class: "select-empty" }, t("select.no_matches")));
    }
  }

  function optionNode(option, index) {
    const classes = ["select-option", option.value === current ? "is-selected" : "", index === active ? "is-active" : ""];
    return h("li", { class: classes.filter(Boolean).join(" "), role: "option", "aria-selected": String(option.value === current), onClick: () => pick(option.value) }, renderOption(option));
  }

  function move(step) {
    if (visible.length === 0) {
      return;
    }
    active = (active + step + visible.length) % visible.length;
    list.querySelectorAll(".select-option").forEach((item, index) => item.classList.toggle("is-active", index === active));
    list.children[active].scrollIntoView({ block: "nearest" });
  }

  function place() {
    const rect = node.getBoundingClientRect();
    const above = window.innerHeight - rect.bottom < MAX_LIST_HEIGHT && rect.top > window.innerHeight - rect.bottom;
    popup.style.minWidth = `${rect.width}px`;
    popup.style.left = `${rect.left}px`;
    popup.style.top = above ? "" : `${rect.bottom + GAP}px`;
    popup.style.bottom = above ? `${window.innerHeight - rect.top + GAP}px` : "";
  }

  function onKeyDown(event) {
    if (!isOpen) {
      if (event.key === "ArrowDown" && event.target === trigger) {
        event.preventDefault();
        open();
      }
      return;
    }
    const handlers = {
      ArrowDown: () => move(1),
      ArrowUp: () => move(-1),
      Enter: () => visible[active] && pick(visible[active].value),
      Escape: () => close(true),
      Tab: () => close(),
    };
    if (handlers[event.key]) {
      if (event.key !== "Tab") {
        event.preventDefault();
        event.stopPropagation();
      }
      handlers[event.key]();
    }
  }

  function onOutside(event) {
    if (!node.contains(event.target) && !popup.contains(event.target)) {
      close();
    }
  }

  function onScroll(event) {
    if (!popup.contains(event.target)) {
      close();
    }
  }

  function open() {
    isOpen = true;
    trigger.setAttribute("aria-expanded", "true");
    node.classList.add("is-open");
    if (search) {
      search.value = "";
    }
    renderOptions();
    document.body.append(popup);
    place();
    document.addEventListener("pointerdown", onOutside);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", close);
    (search ?? list).focus({ preventScroll: true });
  }

  function close(refocus = false) {
    if (!isOpen) {
      return;
    }
    isOpen = false;
    trigger.setAttribute("aria-expanded", "false");
    node.classList.remove("is-open");
    popup.remove();
    document.removeEventListener("pointerdown", onOutside);
    window.removeEventListener("scroll", onScroll, true);
    window.removeEventListener("resize", close);
    if (refocus === true) {
      trigger.focus();
    }
  }

  function pick(next) {
    current = next;
    renderValue();
    close(true);
    onChange(current);
  }

  node.addEventListener("keydown", onKeyDown);
  popup.addEventListener("keydown", onKeyDown);
  search?.addEventListener("input", renderOptions);
  renderValue();

  return {
    node,
    getValue: () => current,
    set(next) {
      current = next;
      renderValue();
    },
    setItems(next, nextValue = current) {
      options = next.map(normalize);
      current = nextValue;
      renderValue();
    },
    dispose: close,
  };
}
