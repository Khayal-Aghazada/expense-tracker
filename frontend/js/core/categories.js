import { api } from "../api.js";
import { h } from "./escape.js";
import { t } from "./i18n.js";
import { state } from "./state.js";

const CATEGORIES_PATH = "/api/categories";
const FALLBACK = "Other";
export const TOTAL_CATEGORY = "__TOTAL__";
const CUSTOM_COLORS = 8;
const ICON_SIZE = "16";
const SVG_NS = "http://www.w3.org/2000/svg";
const SVG_ATTRIBUTES = { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", "stroke-width": "2", "stroke-linecap": "round", "stroke-linejoin": "round" };
const STYLES = {
  Salary: { key: "salary", icon: '<path d="M3 7h15a3 3 0 0 1 3 3v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M3 7l12-3v3"/><circle cx="17" cy="14" r="1"/>' },
  Bank: { key: "bank", icon: '<path d="M3 10l9-6 9 6"/><path d="M5 10v8M10 10v8M14 10v8M19 10v8"/><path d="M3 20h18"/>' },
  Family: { key: "family", icon: '<circle cx="9" cy="8" r="3"/><circle cx="17" cy="9" r="2.5"/><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6"/><path d="M16 14.2c2.8 0 5 2.2 5 5"/>' },
  Groceries: { key: "groceries", icon: '<circle cx="9" cy="20" r="1"/><circle cx="18" cy="20" r="1"/><path d="M2 3h3l3 12h11l2-8H6"/>' },
  Entertainment: { key: "entertainment", icon: '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/>' },
  "Cafe/Restaurants": { key: "cafe", icon: '<path d="M4 8h13v5a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"/><path d="M17 10h2a2 2 0 0 1 0 4h-2"/><path d="M8 3v2M12 3v2"/>' },
  Shopping: { key: "shopping", icon: '<path d="M5 8h14l-1 12H6z"/><path d="M9 8V6a3 3 0 0 1 6 0v2"/>' },
  Internet: { key: "internet", icon: '<path d="M2 9a15 15 0 0 1 20 0"/><path d="M5 12.5a10 10 0 0 1 14 0"/><path d="M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r="1"/>' },
  "Rent Insurance": { key: "rent", icon: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/><path d="M10 20v-6h4v6"/>' },
  Transport: { key: "transport", icon: '<rect x="4" y="3" width="16" height="14" rx="3"/><path d="M4 11h16M8 17v2M16 17v2"/>' },
  Debt: { key: "debt", icon: '<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/>' },
  [TOTAL_CATEGORY]: { key: "total", icon: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>' },
  [FALLBACK]: { key: "other", icon: '<circle cx="6" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18" cy="12" r="1"/>' },
};

const CUSTOM_ICONS = {
  Subscriptions: '<path d="M17 2l4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  Rent: STYLES["Rent Insurance"].icon,
  Insurance: '<path d="M12 3l8 3v6c0 4.5-3.4 8.2-8 9-4.6-.8-8-4.5-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
};

function customStyle(name) {
  const hash = [...name].reduce((sum, char) => (sum * 31 + char.codePointAt(0)) % CUSTOM_COLORS, 0);
  return { key: `custom-${hash}`, icon: CUSTOM_ICONS[name] ?? STYLES[FALLBACK].icon };
}

function styleOf(name) {
  return STYLES[name] ?? (name ? customStyle(name) : STYLES[FALLBACK]);
}

export async function loadCategories(user) {
  try {
    state.categories = user ? await api.get(CATEGORIES_PATH) : [];
  } catch {
    state.categories = [];
  }
}

export function categoryName(name) {
  return name in STYLES ? t(`category.name_${STYLES[name].key}`) : name;
}

export function categoryOptions(names) {
  return names.map((name) => ({ value: name, text: categoryName(name) }));
}

export function categoryColor(name) {
  return `var(--cat-${styleOf(name).key})`;
}

export function categoryHex(name, alpha = 1) {
  const hex = getComputedStyle(document.documentElement).getPropertyValue(`--cat-${styleOf(name).key}`).trim();
  if (alpha === 1) {
    return hex;
  }
  const [red, green, blue] = [1, 3, 5].map((start) => parseInt(hex.slice(start, start + 2), 16));
  return `rgba(${red}, ${green}, ${blue}, ${alpha})`;
}

function iconOf(name) {
  const markup = `<svg xmlns="${SVG_NS}">${styleOf(name).icon}</svg>`;
  const svg = document.importNode(new DOMParser().parseFromString(markup, "image/svg+xml").documentElement, true);
  Object.entries({ width: ICON_SIZE, height: ICON_SIZE, ...SVG_ATTRIBUTES }).forEach(([key, value]) => svg.setAttribute(key, value));
  return svg;
}

export function categoryBadge(name) {
  const badge = h("span", { class: "cat-badge", "aria-hidden": "true" }, iconOf(name));
  badge.style.setProperty("--cat", categoryColor(name));
  return badge;
}

export function categoryLabel(name) {
  return h("span", { class: "cat-label" }, categoryBadge(name), h("span", { class: "cat-name" }, categoryName(name)));
}
