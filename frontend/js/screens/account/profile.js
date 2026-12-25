import { api } from "../../api.js";
import { h } from "../../core/escape.js";
import { CURRENCIES } from "../../core/format.js";
import { t } from "../../core/i18n.js";
import { applyErrors, control, field, orWrongPassword, passwordPrompt, validatePassword, withBusy } from "../../core/field.js";
import { openModal } from "../../core/modal.js";
import { notifyError, notifySuccess } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { setUser, state } from "../../core/state.js";
import { trackUnsaved } from "../../core/unsaved.js";

const PROFILE_PATH = "/api/account/profile";
const EMAIL_PATH = "/api/account/email";
const MAX_NAME_LENGTH = 120;
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function normalizedEmail(input) {
  return input.value.trim().toLowerCase();
}

function validate(inputs) {
  const errors = {};
  if (inputs.name.value.trim().length > MAX_NAME_LENGTH) {
    errors.name = t("common.at_most", { max: MAX_NAME_LENGTH });
  }
  if (!EMAIL_PATTERN.test(inputs.email.value.trim())) {
    errors.email = t("profile.invalid_email");
  }
  return errors;
}

function toPayload(inputs) {
  return { full_name: inputs.name.value.trim() || null, preferred_currency: inputs.currency.value };
}

function confirmEmailChange(newEmail) {
  const prompt = passwordPrompt({ label: t("profile.current_password") });
  openModal({
    title: t("profile.confirm_email_title"),
    fields: [{ node: h("p", { class: "form-hint" }, t("profile.email_notice")) }, ...prompt.fields],
    widgets: [],
    focus: prompt.input,
    validate: () => validatePassword(prompt.input),
    submit: async () => {
      await orWrongPassword(() => api.post(EMAIL_PATH, { new_email: newEmail, password: prompt.input.value }));
      notifySuccess(t("profile.verification_sent"));
      setUser(null);
    },
    submitLabel: t("profile.change_email"),
  });
}

export function render() {
  const user = state.user;
  const inputs = {
    name: control("input", { type: "text", maxlength: MAX_NAME_LENGTH, value: user.full_name ?? "" }),
    email: control("input", { type: "email", autocomplete: "email", value: user.email }),
    currency: control("select", {}, CURRENCIES.map((code) => h("option", { value: code, selected: code === user.preferred_currency }, code))),
  };
  const fields = {
    name: field(t("profile.full_name"), inputs.name),
    email: field(t("profile.email"), inputs.email),
    currency: field(t("profile.currency"), inputs.currency),
  };
  const notice = h("p", { class: "form-hint", hidden: true }, t("profile.email_notice"));
  const save = h("button", { class: "btn", type: "button", onClick: submit }, t("common.save"));

  inputs.email.addEventListener("input", () => {
    notice.hidden = normalizedEmail(inputs.email) === user.email;
  });
  trackUnsaved(() => inputs.name.value.trim() !== (user.full_name ?? "") || normalizedEmail(inputs.email) !== user.email || inputs.currency.value !== user.preferred_currency);

  async function submit() {
    const errors = validate(inputs);
    applyErrors({ name: fields.name, email: fields.email }, errors);
    if (Object.keys(errors).length > 0) {
      return;
    }
    await withBusy(save, async () => {
      try {
        Object.assign(user, await api.patch(PROFILE_PATH, toPayload(inputs)));
        if (normalizedEmail(inputs.email) === user.email) {
          notifySuccess(t("profile.saved"));
        } else {
          confirmEmailChange(normalizedEmail(inputs.email));
        }
      } catch (error) {
        notifyError(error);
      }
    });
  }

  return card(t("profile.title"), fields.name.node, fields.email.node, notice, fields.currency.node, h("div", { class: "form-actions" }, save));
}
