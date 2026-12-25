import { api } from "../../api.js";
import { h } from "../../core/escape.js";
import { control, field, withBusy } from "../../core/field.js";
import { t, tn } from "../../core/i18n.js";
import { notifyError, notifySuccess } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { state } from "../../core/state.js";
import { trackUnsaved } from "../../core/unsaved.js";

const PROFILE_PATH = "/api/account/profile";
const SEND_PATH = "/api/recurring/reminders/send";
const MAX_REMINDER_DAYS = 30;
const WHOLE_NUMBER = /^\d+$/;

function describe(sent) {
  return sent === 0 ? t("reminders.none") : tn("reminders.sent", sent);
}

export function render() {
  const user = state.user;
  const input = control("input", { type: "number", min: 0, max: MAX_REMINDER_DAYS, step: 1, value: user.reminder_days });
  const days = field(t("profile.reminder_days"), input);
  const save = h("button", { class: "btn", type: "button", onClick: submit }, t("common.save"));
  const send = h("button", { class: "btn btn-ghost", type: "button", onClick: sendNow }, t("reminders.send"));
  trackUnsaved(() => input.value.trim() !== String(user.reminder_days));

  async function submit() {
    const valid = WHOLE_NUMBER.test(input.value.trim()) && Number(input.value) <= MAX_REMINDER_DAYS;
    days.setError(valid ? "" : t("profile.invalid_reminder", { max: MAX_REMINDER_DAYS }));
    if (!valid) {
      return;
    }
    await withBusy(save, async () => {
      try {
        Object.assign(user, await api.patch(PROFILE_PATH, { reminder_days: Number(input.value) }));
        notifySuccess(t("preferences.saved"));
      } catch (error) {
        notifyError(error);
      }
    });
  }

  async function sendNow() {
    await withBusy(send, async () => {
      try {
        notifySuccess(describe((await api.post(SEND_PATH)).sent));
      } catch (error) {
        notifyError(error);
      }
    });
  }

  return card(t("reminders.title"), h("p", { class: "muted" }, t("reminders.hint")), days.node, h("div", { class: "form-actions" }, send, save));
}
