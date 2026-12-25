import en from "../locales/en.js";
import ru from "../locales/ru.js";

const DICTIONARIES = { en, ru };
const LOCALE_TAGS = { en: "en-GB", ru: "ru-RU" };
const STORAGE_KEY = "language";
const DEFAULT_LANGUAGE = "en";
const PLURAL_FALLBACK = "other";
const PLACEHOLDER = /\{(\w+)\}/g;
const listeners = new Set();
const rules = new Map();

export const LANGUAGES = Object.keys(DICTIONARIES);

function readStored() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    return LANGUAGES.includes(stored) ? stored : DEFAULT_LANGUAGE;
  } catch {
    return DEFAULT_LANGUAGE;
  }
}

function writeStored(value) {
  try {
    localStorage.setItem(STORAGE_KEY, value);
  } catch {
    return;
  }
}

let language = readStored();
document.documentElement.lang = language;

function lookup(key) {
  return DICTIONARIES[language][key] ?? en[key];
}

function fill(text, params) {
  return text.replace(PLACEHOLDER, (match, name) => String(params[name] ?? match));
}

export function t(key, params = {}) {
  return fill(lookup(key) ?? key, params);
}

export function tn(key, count, params = {}) {
  if (!rules.has(language)) {
    rules.set(language, new Intl.PluralRules(LOCALE_TAGS[language]));
  }
  const text = lookup(`${key}.${rules.get(language).select(count)}`) ?? lookup(`${key}.${PLURAL_FALLBACK}`) ?? key;
  return fill(text, { count, ...params });
}

export function locale() {
  return LOCALE_TAGS[language];
}

export function getLanguage() {
  return language;
}

export function setLanguage(next) {
  if (!LANGUAGES.includes(next) || next === language) {
    return;
  }
  language = next;
  writeStored(next);
  document.documentElement.lang = next;
  listeners.forEach((listener) => listener(next));
}

export function onLanguageChange(listener) {
  listeners.add(listener);
}

export function localized(options) {
  return options.map((option) => ({ ...option, text: t(option.text) }));
}
