import { api } from "../../api.js";
import { formatVienna } from "../../core/datetime.js";
import { h } from "../../core/escape.js";
import { withBusy } from "../../core/field.js";
import { t } from "../../core/i18n.js";
import { notifyError } from "../../core/notify.js";
import { card, loadInto } from "../../core/section.js";
import { trackUnsaved } from "../../core/unsaved.js";

const NOTEPAD_PATH = "/api/account/notepad";
const MAX_LENGTH = 100000;

export function render() {
  const body = h("div", { class: "notepad-body" });
  loadInto(body, () => api.get(NOTEPAD_PATH), buildEditor);
  return card(t("notepad.title"), body);
}

function buildEditor(notepad) {
  let saved = notepad.content;
  const area = h("textarea", { class: "text-input notepad", rows: 8, maxlength: MAX_LENGTH, placeholder: t("notepad.placeholder") }, notepad.content);
  const indicator = h("span", { class: "chip" });
  const save = h("button", { class: "btn", type: "button", onClick: submit }, t("common.save"));
  const isDirty = () => area.value !== saved;

  function sync(savedAt) {
    indicator.className = `chip ${isDirty() ? "is-today" : "is-paid"}`;
    indicator.textContent = isDirty() ? t("notepad.unsaved") : savedAt ? t("notepad.saved_at", { time: formatVienna(savedAt) }) : t("notepad.saved");
    save.disabled = !isDirty();
  }

  async function submit() {
    await withBusy(save, async () => {
      try {
        const result = await api.put(NOTEPAD_PATH, { content: area.value });
        saved = result.content;
        sync(result.updated_at);
      } catch (error) {
        notifyError(error);
      }
    });
  }

  area.addEventListener("input", () => sync());
  trackUnsaved(isDirty);
  sync(notepad.updated_at);
  return h("div", { class: "notepad-editor" }, area, h("div", { class: "form-actions" }, indicator, save));
}
