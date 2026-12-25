import { h } from "./escape.js";
import { icon } from "./icons.js";

export function iconButton(name, title, onClick, extraClass = "") {
  const button = h("button", { class: `icon-btn ${extraClass}`.trim(), type: "button", title, "aria-label": title }, icon(name));
  button.addEventListener("click", onClick);
  return button;
}

export function setIconButton(button, name, title) {
  button.replaceChildren(icon(name));
  button.title = title;
  button.setAttribute("aria-label", title);
}
