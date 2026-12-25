import { api } from "../api.js";
import { h, mount } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { setUser } from "../core/state.js";

const MIN_PASSWORD_LENGTH = 10;
const TOTP_REQUIRED = 428;

const LOGIN_ERRORS = { 401: "login.error_credentials", 422: "login.error_values", 429: "login.error_attempts" };
const REGISTER_ERRORS = { 422: "login.error_register_values", 429: "login.error_attempts" };

function field(label, name, attributes = {}) {
  const input = h("input", { name, required: true, ...attributes });
  return { input, node: h("label", { class: "field" }, label, input) };
}

function messageLine() {
  const node = h("p", { class: "form-message", role: "alert" });
  return {
    node,
    error(text) {
      node.className = "form-message";
      node.textContent = text;
    },
    success(text) {
      node.className = "form-message is-success";
      node.textContent = text;
    },
  };
}

function guarded(button, message, action) {
  return async (event) => {
    event.preventDefault();
    button.disabled = true;
    try {
      await action();
    } catch (error) {
      message.error(error.message);
    } finally {
      button.disabled = false;
    }
  };
}

function signInForm() {
  const email = field(t("login.email"), "email", { type: "email", autocomplete: "username" });
  const password = field(t("login.password"), "password", { type: "password", autocomplete: "current-password" });
  const code = field(t("login.code"), "totp_code", { autocomplete: "one-time-code", inputmode: "numeric" });
  code.node.hidden = true;
  code.input.required = false;
  const message = messageLine();
  const submit = h("button", { class: "btn", type: "submit" }, t("login.sign_in"));

  async function signIn() {
    const body = { email: email.input.value, password: password.input.value };
    if (!code.node.hidden) {
      body.totp_code = code.input.value;
    }
    try {
      setUser(await api.post("/api/auth/login", body));
    } catch (error) {
      password.input.value = "";
      if (error.status === TOTP_REQUIRED) {
        code.node.hidden = false;
        code.input.required = true;
        code.input.focus();
      }
      throw new Error(t(error.status === TOTP_REQUIRED ? "login.enter_code" : (LOGIN_ERRORS[error.status] ?? "login.error_sign_in")));
    }
  }

  return h("form", { class: "form", onSubmit: guarded(submit, message, signIn) }, email.node, password.node, code.node, message.node, submit);
}

function registerForm() {
  const name = field(t("login.name_optional"), "full_name", { autocomplete: "name", required: false, maxlength: 120 });
  const email = field(t("login.email"), "email", { type: "email", autocomplete: "email" });
  const password = field(t("login.password"), "password", { type: "password", autocomplete: "new-password", minlength: MIN_PASSWORD_LENGTH });
  const message = messageLine();
  const submit = h("button", { class: "btn", type: "submit" }, t("login.create_account"));

  async function register() {
    const body = { email: email.input.value, password: password.input.value };
    if (name.input.value.trim()) {
      body.full_name = name.input.value;
    }
    try {
      await api.post("/api/auth/register", body);
      password.input.value = "";
      message.success(t("login.registered"));
    } catch (error) {
      throw new Error(t(REGISTER_ERRORS[error.status] ?? "login.error_register", { min: MIN_PASSWORD_LENGTH }));
    }
  }

  return h("form", { class: "form", onSubmit: guarded(submit, message, register) }, name.node, email.node, password.node, message.node, submit);
}

function authTabs(container) {
  const forms = { signin: { label: "login.sign_in", build: signInForm }, register: { label: "login.create_account", build: registerForm } };
  const body = h("div");
  const tabs = h("div", { class: "tabs", role: "tablist" });

  function select(id) {
    mount(body, forms[id].build());
    [...tabs.children].forEach((tab) => tab.classList.toggle("is-active", tab.dataset.id === id));
  }

  Object.entries(forms).forEach(([id, { label }]) => tabs.append(h("button", { class: "tab", type: "button", role: "tab", "data-id": id, onClick: () => select(id) }, t(label))));
  mount(container, tabs, body);
  select("signin");
}

function verification(container, token) {
  const status = h("p", { class: "form-message" }, t("login.verifying"));
  mount(container, status, h("a", { class: "link", href: "#/login" }, t("login.back")));
  api
    .post("/api/auth/verify-email", { token })
    .then(() => {
      status.className = "form-message is-success";
      status.textContent = t("login.verified");
    })
    .catch(() => {
      status.textContent = t("login.verify_failed");
    });
}

export function render(container, params) {
  const card = h("section", { class: "card auth-card" }, h("h1", {}, t("app.name")));
  const panel = h("div", { class: "form" });
  card.append(panel);
  mount(container, card);
  const token = params.get("token");
  if (token) {
    verification(panel, token);
  } else {
    authTabs(panel);
  }
}
