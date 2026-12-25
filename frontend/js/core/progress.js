import { h } from "./escape.js";

export function progressBar(percent) {
  const fill = h("div", { class: "progress-fill" });
  fill.style.width = `${percent}%`;
  return h("div", { class: "progress-bar" }, fill);
}
