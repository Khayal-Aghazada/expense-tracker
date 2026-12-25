import { h } from "./escape.js";
import { t } from "./i18n.js";

export const WRONG_PASSWORD = "wrong_password";
const INPUT_LENGTH = { date: 10, "datetime-local": 16 };

export function control(tag, options = {}, ...children) {
  return h(tag, { class: "pill-input", autocomplete: "off", ...options }, ...children);
}

export function checkbox({ label, checked = false, onChange }) {
  const input = h("input", { class: "check", type: "checkbox", "aria-label": label, checked });
  input.addEventListener("change", () => onChange?.(input.checked));
  return input;
}

function bound(input, values, name, event = "input") {
  input.addEventListener(event, () => {
    values[name] = input.value;
  });
  return input;
}

export function textInput(values, name, options = {}) {
  return bound(h("input", { class: "text-input", type: "text", autocomplete: "off", ...options, value: values[name] }), values, name);
}

export function textArea(values, name, options = {}) {
  return bound(h("textarea", { rows: 3, placeholder: t("common.optional"), ...options }, values[name]), values, name);
}

export function dateInput(values, name, { type = "date", className = "text-input" } = {}) {
  return bound(h("input", { class: className, type, value: (values[name] ?? "").slice(0, INPUT_LENGTH[type]) }), values, name);
}

export function selectInput(values, name, items) {
  const options = items.map((item) => (typeof item === "object" ? item : { value: item, text: item }));
  const children = options.map(({ value, text }) => h("option", { value, selected: value === values[name] }, text));
  return bound(control("select", {}, children), values, name, "change");
}

export function toggle(values, name) {
  const input = h("input", { class: "switch", type: "checkbox", checked: values[name] });
  input.addEventListener("change", () => {
    values[name] = input.checked;
  });
  return input;
}

export function field(label, input) {
  const error = h("p", { class: "field-error" });
  return {
    node: h("div", { class: "form-field" }, h("span", { class: "field-label" }, label), input, error),
    setError: (message) => {
      error.textContent = message ?? "";
    },
  };
}

export function applyErrors(fields, errors) {
  for (const [name, entry] of Object.entries(fields)) {
    entry.setError(errors[name]);
  }
}

export async function withBusy(button, task) {
  button.disabled = true;
  try {
    return await task();
  } finally {
    button.disabled = false;
  }
}

export async function orWrongPassword(task) {
  try {
    return await task();
  } catch (error) {
    throw error.status === 403 ? Object.assign(new Error(t("error.wrong_password")), { code: WRONG_PASSWORD }) : error;
  }
}

export function passwordPrompt({ label = t("field.password") } = {}) {
  const input = control("input", { type: "password", autocomplete: "current-password" });
  return { input, fields: [{ name: "password", label, control: input }] };
}

export function validatePassword(input) {
  return input.value ? {} : { password: t("field.enter_password") };
}
