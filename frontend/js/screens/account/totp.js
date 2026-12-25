import { api } from "../../api.js";
import { h } from "../../core/escape.js";
import { t } from "../../core/i18n.js";
import { control, orWrongPassword, passwordPrompt, validatePassword, withBusy } from "../../core/field.js";
import { iconButton } from "../../core/icon-button.js";
import { openModal } from "../../core/modal.js";
import { notifyError, notifySuccess } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { state } from "../../core/state.js";

const TOTP_PATH = "/api/account/totp";
const CODE_PATTERN = /^\d{6}$/;

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    notifySuccess(t("totp.copied"));
  } catch (error) {
    notifyError(error);
  }
}

function copyRow(value) {
  return h("div", { class: "copy-row" }, h("code", { class: "secret-box" }, value), iconButton("copy", t("totp.copy"), () => copyText(value)));
}

function showRecoveryCodes(codes) {
  openModal({
    title: t("totp.recovery_title"),
    fields: [
      { node: h("p", { class: "form-message" }, t("totp.recovery_warning")) },
      { node: h("div", { class: "recovery-codes" }, codes.map((code) => h("code", {}, code))) },
      { node: h("button", { class: "btn btn-ghost", type: "button", onClick: () => copyText(codes.join("\n")) }, t("totp.copy_all")) },
    ],
    widgets: [],
    focus: document.body,
    validate: () => ({}),
    submit: async () => {},
    submitLabel: t("totp.saved_them"),
  });
}

export function render() {
  const body = h("div", { class: "totp-body" });
  const root = card(t("totp.title"), body);

  function draw() {
    const enabled = state.user.totp_enabled;
    const toggle = h("button", { class: enabled ? "btn btn-ghost" : "btn", type: "button", onClick: () => (enabled ? disable() : enable(toggle)) }, enabled ? t("totp.disable") : t("totp.enable"));
    body.replaceChildren(
      h(
        "div",
        { class: "totp-status" },
        h("span", { class: `chip ${enabled ? "is-upcoming" : "is-paid"}` }, enabled ? t("totp.enabled") : t("totp.disabled")),
        h("span", { class: "muted" }, enabled ? t("totp.enabled_hint") : t("totp.disabled_hint")),
        toggle,
      ),
    );
  }

  async function enable(button) {
    await withBusy(button, async () => {
      try {
        const setup = await api.post(`${TOTP_PATH}/setup`);
        confirmEnable(setup);
      } catch (error) {
        notifyError(error);
      }
    });
  }

  function confirmEnable({ secret, uri }) {
    const code = control("input", { type: "text", inputmode: "numeric", maxlength: 6, placeholder: "123456", autocomplete: "one-time-code" });
    openModal({
      title: t("totp.enable_title"),
      fields: [
        { node: h("p", { class: "form-hint" }, t("totp.setup_hint")) },
        { node: h("div", { class: "form-field" }, h("span", { class: "field-label" }, t("totp.secret")), copyRow(secret)) },
        { node: h("div", { class: "form-field" }, h("span", { class: "field-label" }, t("totp.uri")), copyRow(uri)) },
        { name: "code", label: t("totp.code_label"), control: code },
      ],
      widgets: [],
      focus: code,
      validate: () => (CODE_PATTERN.test(code.value.trim()) ? {} : { code: t("totp.code_invalid") }),
      submit: async () => {
        const { codes } = await api.post(`${TOTP_PATH}/enable`, { code: code.value.trim() });
        state.user.totp_enabled = true;
        draw();
        showRecoveryCodes(codes);
      },
      submitLabel: t("common.confirm"),
    });
  }

  function disable() {
    const prompt = passwordPrompt({ label: t("totp.confirm_password") });
    openModal({
      title: t("totp.disable_title"),
      fields: prompt.fields,
      widgets: [],
      focus: prompt.input,
      validate: () => validatePassword(prompt.input),
      submit: async () => {
        await orWrongPassword(() => api.post(`${TOTP_PATH}/disable`, { password: prompt.input.value }));
        state.user.totp_enabled = false;
        draw();
        notifySuccess(t("totp.disabled_toast"));
      },
      submitLabel: t("totp.disable"),
    });
  }

  draw();
  return root;
}
