import { h } from "./escape.js";
import { t } from "./i18n.js";

const DISPLAY_TIME = 4000;
const MS_PER_SECOND = 1000;
let host = null;

function show(tone, content, time) {
  host ??= document.body.appendChild(h("div", { class: "toast-host", role: "status" }));
  const toast = h("div", { class: `toast is-${tone}` }, content);
  const timer = setTimeout(dismiss, time);
  function dismiss() {
    clearTimeout(timer);
    toast.remove();
  }
  host.append(toast);
  return dismiss;
}

export function notifyError(error) {
  show("error", error.message, DISPLAY_TIME);
}

export function notifySuccess(message) {
  show("success", message, DISPLAY_TIME);
}

export function notifyUndo(message, seconds, onUndo) {
  const undo = h("button", { class: "btn", type: "button" }, t("common.undo"));
  const dismiss = show("info", h("div", { class: "undo-toast" }, h("span", {}, message), undo), seconds * MS_PER_SECOND);
  undo.addEventListener("click", async () => {
    dismiss();
    try {
      await onUndo();
    } catch (error) {
      notifyError(error);
    }
  });
}
