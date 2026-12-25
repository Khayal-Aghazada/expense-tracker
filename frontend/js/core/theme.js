import { installBackground } from "./background.js";

const STORAGE_KEY = "theme";
const MODES = ["dark", "light", "system"];
const DEFAULT_MODE = "system";
const THEME_EVENT = "themechange";
const lightQuery = window.matchMedia("(prefers-color-scheme: light)");

function storedMode() {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return MODES.includes(value) ? value : DEFAULT_MODE;
  } catch {
    return DEFAULT_MODE;
  }
}

let mode = storedMode();

function resolved() {
  return mode === "light" || (mode === "system" && lightQuery.matches) ? "light" : "dark";
}

function apply() {
  document.documentElement.dataset.theme = resolved();
  document.dispatchEvent(new CustomEvent(THEME_EVENT));
}

export function getMode() {
  return mode;
}

export function setMode(next) {
  mode = next;
  try {
    localStorage.setItem(STORAGE_KEY, next);
  } catch {
    mode = next;
  }
  apply();
}

export function nextMode() {
  return MODES[(MODES.indexOf(mode) + 1) % MODES.length];
}

export function onThemeChange(handler) {
  document.addEventListener(THEME_EVENT, handler);
}

export function installTheme() {
  lightQuery.addEventListener("change", () => mode === "system" && apply());
  installBackground();
}
