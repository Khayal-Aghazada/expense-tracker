import { h } from "./escape.js";
import { t } from "./i18n.js";
import { icon } from "./icons.js";

export const MAX_TAGS = 10;
export const MAX_TAG_LENGTH = 30;
const NAME_PATTERN = /^[\p{L}\p{N}\p{M}_ -]+$/u;
const SUGGESTION_LIMIT = 8;
const SEPARATOR = ",";

export function tagChips(names) {
  return names?.length ? h("span", { class: "tag-chips-inline" }, names.map((name) => h("span", { class: "tag-chip" }, name))) : null;
}

export function createTagInput({ tags = [], onChange = () => {} }) {
  let selected = [...tags];
  let known = [];
  const chips = h("span", { class: "tag-chips" });
  const input = h("input", { class: "tag-input-field", type: "text", maxlength: MAX_TAG_LENGTH, autocomplete: "off", placeholder: t("tags.placeholder"), "aria-label": t("tags.label") });
  const box = h("div", { class: "tag-input-box" }, chips, input);
  const list = h("ul", { class: "tag-suggestions", role: "listbox", hidden: true });
  const hint = h("p", { class: "field-error" });
  const node = h("div", { class: "tag-input" }, box, list, hint);

  function drawChips() {
    chips.replaceChildren(
      ...selected.map((name) =>
        h("span", { class: "tag-chip" }, name, h("button", { class: "tag-chip-remove", type: "button", "aria-label": t("tags.remove", { name }), onClick: () => remove(name) }, icon("close"))),
      ),
    );
  }

  function changed() {
    drawChips();
    onChange([...selected]);
  }

  function remove(name) {
    selected = selected.filter((item) => item !== name);
    changed();
  }

  function add(raw) {
    const name = raw.trim();
    if (!name) {
      return true;
    }
    if (!NAME_PATTERN.test(name)) {
      hint.textContent = t("tags.error_invalid");
      return false;
    }
    if (selected.some((item) => item.toLowerCase() === name.toLowerCase())) {
      hint.textContent = "";
      return true;
    }
    if (selected.length >= MAX_TAGS) {
      hint.textContent = t("tags.error_max", { max: MAX_TAGS });
      return false;
    }
    hint.textContent = "";
    selected.push(name);
    changed();
    return true;
  }

  function commit() {
    if (add(input.value)) {
      input.value = "";
    }
    drawSuggestions();
  }

  function drawSuggestions() {
    const query = input.value.trim().toLowerCase();
    const taken = new Set(selected.map((name) => name.toLowerCase()));
    const matches = known.filter((name) => !taken.has(name.toLowerCase()) && name.toLowerCase().includes(query)).slice(0, SUGGESTION_LIMIT);
    list.replaceChildren(...matches.map((name) => h("li", { class: "tag-suggestion", role: "option", onMouseDown: (event) => pick(event, name) }, name)));
    list.hidden = matches.length === 0 || document.activeElement !== input;
  }

  function pick(event, name) {
    event.preventDefault();
    add(name);
    input.value = "";
    drawSuggestions();
  }

  input.addEventListener("input", () => {
    if (input.value.includes(SEPARATOR)) {
      const parts = input.value.split(SEPARATOR);
      input.value = parts.pop();
      parts.forEach(add);
    }
    drawSuggestions();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && input.value.trim()) {
      event.preventDefault();
      event.stopPropagation();
      commit();
    } else if (event.key === "Backspace" && input.value === "" && selected.length > 0) {
      remove(selected[selected.length - 1]);
    }
  });
  input.addEventListener("focus", drawSuggestions);
  input.addEventListener("blur", () => {
    commit();
    list.hidden = true;
  });
  box.addEventListener("click", () => input.focus());
  drawChips();

  return {
    node,
    input,
    setSuggestions(names) {
      known = names;
    },
    dispose() {},
  };
}
