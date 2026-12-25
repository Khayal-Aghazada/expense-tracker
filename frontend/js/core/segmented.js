import { h } from "./escape.js";

export function segmented(options, initial, onChange) {
  const buttons = options.map((option) => h("button", { class: "tab", type: "button", onClick: () => select(option.value) }, option.text));

  function set(value) {
    options.forEach((option, index) => buttons[index].classList.toggle("is-active", option.value === value));
  }

  function select(value) {
    set(value);
    onChange(value);
  }

  set(initial);
  return { node: h("div", { class: "tabs" }, buttons), set };
}
