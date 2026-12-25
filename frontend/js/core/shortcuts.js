import { getActions } from "./actions.js";
import { state } from "./state.js";
import { nextMode, setMode } from "./theme.js";

const STORAGE_KEY = "shortcuts";
const MODIFIER_KEYS = ["Control", "Alt", "Shift", "Meta"];
const NAVIGATION = ["overview", "calendar", "future-spendings", "debts", "reports", "data-management", "account"];
const EDITABLE = "input, textarea, select, [contenteditable='true']";

export const SHORTCUTS = [
  ...NAVIGATION.map((path, index) => ({
    id: `go.${path}`,
    label: `nav.${path.replaceAll("-", "_")}`,
    combo: `Alt+${index + 1}`,
    run: () => {
      location.hash = `#/${path}`;
    },
  })),
  { id: "action.new", label: "shortcuts.new", combo: "Alt+N", run: () => getActions().primary?.onClick() },
  { id: "action.theme", label: "shortcuts.theme", combo: "Alt+T", run: () => setMode(nextMode()) },
];

function load() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY));
    return value && typeof value === "object" ? value : {};
  } catch {
    return {};
  }
}

let custom = load();

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(custom));
  } catch {
    return;
  }
}

function keyName(event) {
  if (event.code.startsWith("Key")) {
    return event.code.slice(3);
  }
  if (event.code.startsWith("Digit")) {
    return event.code.slice(5);
  }
  if (event.key === " ") {
    return "Space";
  }
  return event.key.length === 1 ? event.key.toUpperCase() : event.key;
}

export function comboOf(event) {
  if (!event.key || !event.code || MODIFIER_KEYS.includes(event.key)) {
    return null;
  }
  const modifiers = [event.ctrlKey && "Ctrl", event.altKey && "Alt", event.shiftKey && "Shift", event.metaKey && "Meta"].filter(Boolean);
  return [...modifiers, keyName(event)].join("+");
}

export function getCombo(id) {
  return id in custom ? custom[id] : SHORTCUTS.find((shortcut) => shortcut.id === id).combo;
}

export function isCustom(id) {
  return id in custom;
}

export function conflictWith(id, combo) {
  return SHORTCUTS.find((shortcut) => shortcut.id !== id && getCombo(shortcut.id) === combo);
}

export function setCombo(id, combo) {
  custom[id] = combo;
  persist();
}

export function resetCombo(id) {
  delete custom[id];
  persist();
}

export function recordCombo(signal) {
  return new Promise((resolve) => {
    function finish(combo) {
      window.removeEventListener("keydown", listener, true);
      resolve(combo);
    }
    function listener(event) {
      const combo = comboOf(event);
      if (!combo) {
        return;
      }
      event.preventDefault();
      event.stopImmediatePropagation();
      finish(combo);
    }
    window.addEventListener("keydown", listener, true);
    signal.addEventListener("abort", () => finish(null));
  });
}

function onKeyDown(event) {
  const combo = comboOf(event);
  if (!combo || event.repeat || !state.user) {
    return;
  }
  const modified = event.ctrlKey || event.altKey || event.metaKey;
  if (!modified && event.target.closest?.(EDITABLE)) {
    return;
  }
  const shortcut = SHORTCUTS.find((entry) => getCombo(entry.id) === combo);
  if (shortcut) {
    event.preventDefault();
    shortcut.run();
  }
}

export function installShortcuts() {
  document.addEventListener("keydown", onKeyDown);
}
