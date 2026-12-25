import { api } from "../../api.js";
import { h } from "../../core/escape.js";
import { WRONG_PASSWORD, applyErrors, control, field, orWrongPassword, withBusy } from "../../core/field.js";
import { t } from "../../core/i18n.js";
import { notifySuccess } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { setUser } from "../../core/state.js";

const PASSWORD_PATH = "/api/account/password";
const MIN_LENGTH = 10;
const MAX_LENGTH = 128;

function passwordInput(autocomplete) {
  return control("input", { type: "password", autocomplete, maxlength: MAX_LENGTH });
}

function validate({ current, next, confirm }) {
  const errors = {};
  if (!current.value) {
    errors.current = t("password.enter_current");
  }
  if (next.value.length < MIN_LENGTH) {
    errors.next = t("password.min_length", { min: MIN_LENGTH });
  } else if (next.value === current.value) {
    errors.next = t("password.different");
  }
  if (confirm.value !== next.value) {
    errors.confirm = t("password.mismatch");
  }
  return errors;
}

export function render() {
  const inputs = { current: passwordInput("current-password"), next: passwordInput("new-password"), confirm: passwordInput("new-password") };
  const fields = {
    current: field(t("password.current"), inputs.current),
    next: field(t("password.new"), inputs.next),
    confirm: field(t("password.confirm"), inputs.confirm),
  };
  const message = h("p", { class: "form-message" });
  const save = h("button", { class: "btn", type: "button", onClick: submit }, t("password.update"));

  async function submit() {
    message.textContent = "";
    const errors = validate(inputs);
    applyErrors(fields, errors);
    if (Object.keys(errors).length > 0) {
      return;
    }
    await withBusy(save, async () => {
      try {
        await orWrongPassword(() => api.post(PASSWORD_PATH, { current_password: inputs.current.value, new_password: inputs.next.value }));
        notifySuccess(t("password.updated"));
        setUser(null);
      } catch (error) {
        if (error.code === WRONG_PASSWORD) {
          fields.current.setError(t("password.current_incorrect"));
        } else {
          message.textContent = error.message;
        }
      }
    });
  }

  return card(t("password.title"), fields.current.node, fields.next.node, fields.confirm.node, message, h("div", { class: "form-actions" }, save));
}
