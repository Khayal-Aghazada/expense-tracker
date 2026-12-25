import { h } from "../../core/escape.js";
import { t } from "../../core/i18n.js";
import { notifyError } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { SHORTCUTS, conflictWith, getCombo, isCustom, recordCombo, resetCombo, setCombo } from "../../core/shortcuts.js";

const CANCEL = "Escape";
const CLEAR = "Backspace";

function row(shortcut) {
  const key = h("button", { class: "btn shortcut-key", type: "button", "aria-label": t(shortcut.label) });
  const reset = h("button", { class: "btn btn-ghost", type: "button" }, t("shortcuts.reset"));
  const sync = () => {
    key.textContent = getCombo(shortcut.id) || t("shortcuts.unassigned");
    reset.hidden = !isCustom(shortcut.id);
  };

  function apply(combo) {
    const taken = conflictWith(shortcut.id, combo);
    if (taken) {
      notifyError(new Error(t("shortcuts.conflict", { action: t(taken.label) })));
      return;
    }
    setCombo(shortcut.id, combo);
  }

  async function assign() {
    const controller = new AbortController();
    key.textContent = t("shortcuts.press");
    key.addEventListener("blur", () => controller.abort(), { once: true });
    const combo = await recordCombo(controller.signal);
    if (combo && combo !== CANCEL) {
      apply(combo === CLEAR ? "" : combo);
    }
    sync();
  }

  key.addEventListener("click", assign);
  reset.addEventListener("click", () => {
    resetCombo(shortcut.id);
    sync();
  });
  sync();
  return h("div", { class: "shortcut-row" }, h("span", { class: "field-label" }, t(shortcut.label)), h("div", { class: "shortcut-controls" }, key, reset));
}

export function render() {
  return card(t("shortcuts.title"), h("p", { class: "muted" }, t("shortcuts.hint")), ...SHORTCUTS.map(row));
}
