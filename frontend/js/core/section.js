import { h } from "./escape.js";
import { t } from "./i18n.js";

export function card(title, ...children) {
  return h("section", { class: "card account-card" }, h("h2", { class: "card-title" }, title), ...children);
}

export async function loadInto(body, task, build) {
  body.replaceChildren(h("p", { class: "muted" }, t("common.loading")));
  try {
    body.replaceChildren(build(await task()));
  } catch (error) {
    body.replaceChildren(h("p", { class: "form-message" }, error.message));
  }
}
