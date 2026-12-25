import { h } from "./escape.js";
import { t } from "./i18n.js";

export function confirmDialog(message, title) {
  return new Promise((resolve) => {
    const accept = h("button", { class: "btn", type: "button", onClick: () => finish(true) }, t("common.ok"));
    const backdrop = h(
      "div",
      { class: "modal-backdrop" },
      h(
        "div",
        { class: "modal confirm-dialog", role: "alertdialog", "aria-modal": "true" },
        h("h2", { class: "card-title" }, title),
        h("p", { class: "confirm-message" }, message),
        h("div", { class: "modal-actions" }, h("button", { class: "btn btn-ghost", type: "button", onClick: () => finish(false) }, t("common.cancel")), accept),
      ),
    );

    function onKeyDown(event) {
      if (event.key !== "Escape" && !(event.key === "Enter" && event.target.tagName !== "BUTTON")) {
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      finish(event.key === "Enter");
    }

    function finish(result) {
      document.removeEventListener("keydown", onKeyDown, true);
      backdrop.remove();
      resolve(result);
    }

    document.addEventListener("keydown", onKeyDown, true);
    document.body.append(backdrop);
    accept.focus();
  });
}

export function openInfoDialog({ title, content, onClose = () => {} }) {
  const backdrop = h(
    "div",
    { class: "modal-backdrop" },
    h(
      "div",
      { class: "modal info-dialog", role: "dialog", "aria-modal": "true" },
      h("h2", { class: "card-title" }, title),
      content,
      h("div", { class: "modal-actions" }, h("button", { class: "btn", type: "button", onClick: close }, t("common.close"))),
    ),
  );

  function onKeyDown(event) {
    if (event.key === "Escape") {
      close();
    }
  }

  function close() {
    document.removeEventListener("keydown", onKeyDown);
    backdrop.remove();
    onClose();
  }

  document.addEventListener("keydown", onKeyDown);
  document.body.append(backdrop);
  return close;
}
