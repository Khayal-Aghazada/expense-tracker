import { h } from "./escape.js";
import { t } from "./i18n.js";

export function openModal({ title, fields, widgets = [], focus, validate, submit, submitLabel = t("common.save") }) {
  const errorNodes = {};
  const rowNodes = {};
  let saving = false;

  const rows = fields.map(({ name, label, control, node }) => {
    if (node) {
      return node;
    }
    errorNodes[name] = h("p", { class: "field-error" });
    rowNodes[name] = h("div", { class: "form-field" }, h("span", { class: "field-label" }, label), control, errorNodes[name]);
    return rowNodes[name];
  });
  const message = h("p", { class: "form-message" });
  const save = h("button", { class: "btn", type: "button", onClick: run }, submitLabel);
  const backdrop = h(
    "div",
    { class: "modal-backdrop" },
    h(
      "div",
      { class: "modal", role: "dialog", "aria-modal": "true" },
      h("h2", { class: "card-title" }, title),
      rows,
      message,
      h("div", { class: "modal-actions" }, h("button", { class: "btn btn-ghost", type: "button", onClick: close }, t("common.cancel")), save),
    ),
  );

  function showErrors(errors) {
    for (const [name, node] of Object.entries(errorNodes)) {
      node.textContent = errors[name] ?? "";
    }
  }

  async function run() {
    if (saving) {
      return;
    }
    const errors = validate();
    showErrors(errors);
    if (Object.keys(errors).length > 0) {
      return;
    }
    saving = true;
    save.disabled = true;
    message.textContent = "";
    try {
      await submit();
      close();
    } catch (error) {
      message.textContent = error.message;
      saving = false;
      save.disabled = false;
    }
  }

  function onKeyDown(event) {
    if (event.key === "Escape") {
      close();
    } else if (event.key === "Enter" && event.target.tagName !== "BUTTON" && (event.target.tagName !== "TEXTAREA" || event.ctrlKey)) {
      event.preventDefault();
      run();
    }
  }

  function close() {
    document.removeEventListener("keydown", onKeyDown);
    widgets.forEach((widget) => widget.dispose());
    backdrop.remove();
  }

  document.addEventListener("keydown", onKeyDown);
  document.body.append(backdrop);
  focus.focus();
  return { rows: rowNodes };
}
