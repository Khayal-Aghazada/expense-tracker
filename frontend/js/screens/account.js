import { h, mount } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { clearUnsaved } from "../core/unsaved.js";
import * as notes from "./account/notes.js";
import * as preferences from "./account/preferences.js";
import * as profile from "./account/profile.js";
import * as security from "./account/security.js";

const BASE = "#/account";
const TABS = [
  { id: "", label: "account.tab.profile", tab: profile },
  { id: "security", label: "account.tab.security", tab: security },
  { id: "preferences", label: "account.tab.preferences", tab: preferences },
  { id: "notes", label: "account.tab.notes", tab: notes },
];

function tabLink(entry, active) {
  const href = entry.id ? `${BASE}/${entry.id}` : BASE;
  return h("a", { class: `pill${entry === active ? " is-active" : ""}`, href, "aria-current": entry === active ? "page" : null }, t(entry.label));
}

export function render(container, _params, sub) {
  const active = TABS.find((entry) => entry.id === sub) ?? TABS[0];
  const tabs = h("nav", { class: "account-tabs", "aria-label": t("account.tabs") }, TABS.map((entry) => tabLink(entry, active)));
  mount(container, h("div", { class: "account" }, tabs, active.tab.render()));
  return clearUnsaved;
}
