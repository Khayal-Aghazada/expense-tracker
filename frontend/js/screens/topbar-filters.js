import { api } from "../api.js";
import { categoryLabel, categoryOptions } from "../core/categories.js";
import { checkbox, control } from "../core/field.js";
import { h } from "../core/escape.js";
import { localized, t } from "../core/i18n.js";
import { icon } from "../core/icons.js";
import { notifyError } from "../core/notify.js";
import { createPopover } from "../core/popover.js";
import { segmented } from "../core/segmented.js";
import { createSelect } from "../core/select.js";
import { categoriesFor, transactionTypes } from "../core/transactions.js";
import { TRANSFER_TYPE } from "../core/transfers.js";

const CARDS_PATH = "/api/cards";
const TRANSFERS_PATH = "/api/transfers";
const TAGS_PATH = "/api/tags";
const FILTER_KEYS = ["type", "category", "card_id", "tags", "flagged_only", "hide_transfers"];
const RESET_KEYS = [...FILTER_KEYS, "tag_mode"];
const TAG_SEPARATOR = ",";
const TAG_MODES = [
  { value: "any", text: "tags.mode_any" },
  { value: "all", text: "tags.mode_all" },
];

function selectedTags(values) {
  return values.tags ? values.tags.split(TAG_SEPARATOR) : [];
}

export function activeFilterCount(values) {
  return FILTER_KEYS.filter((key) => values[key] !== null && values[key] !== undefined).length;
}

export function createSearch(view) {
  const input = control("input", { type: "search", class: "pill-input topbar-search-input", placeholder: t("overview.search"), "aria-label": t("overview.search"), value: view.get().search ?? "" });
  const field = h("div", { class: "search-field" }, icon("search"), input);
  const toggle = h("button", { class: "topbar-icon-btn search-toggle", type: "button", "aria-label": t("topbar.search_open"), "aria-expanded": "false", onClick: expand }, icon("search"));
  const node = h("div", { class: "topbar-search" }, toggle, field);

  function setExpanded(expanded) {
    node.classList.toggle("is-expanded", expanded);
    toggle.setAttribute("aria-expanded", String(expanded));
  }

  function expand() {
    setExpanded(true);
    input.focus();
  }

  input.addEventListener("input", () => view.set({ search: input.value || null }));
  input.addEventListener("blur", () => setExpanded(input.value !== ""));
  setExpanded(input.value !== "");
  return { node };
}

export function createFilters(view) {
  const badge = h("span", { class: "filter-badge", hidden: true });
  const button = h("button", { class: "topbar-btn", type: "button", "aria-haspopup": "dialog", "aria-expanded": "false" }, icon("filter"), h("span", { class: "topbar-btn-label" }, t("topbar.filters")), badge);
  const typeHost = h("div");
  const tagsHost = h("div", { class: "tag-chips-inline" });
  const mode = segmented(localized(TAG_MODES), view.get().tag_mode, (value) => view.set({ tag_mode: value }));
  const tagsField = h("div", { class: "popover-field", hidden: true }, h("span", { class: "field-label" }, t("tags.title")), tagsHost, mode.node);
  let tagNames = [];
  let type = null;
  const card = createSelect({ searchable: true, clearable: true, value: view.get().card_id, placeholder: t("overview.all_cards"), onChange: (value) => view.set({ card_id: value }) });
  const category = createSelect({ searchable: true, clearable: true, value: view.get().category, placeholder: t("overview.all_categories"), items: categoryOptions(categoriesFor(view.get().type)), renderOption: ({ value }) => categoryLabel(value), onChange: (value) => view.set({ category: value }) });
  const field = (label, node) => h("div", { class: "popover-field" }, h("span", { class: "field-label" }, label), node);
  const flagged = checkbox({ label: t("alerts.flagged_only"), onChange: (checked) => view.set({ flagged_only: checked ? true : null }) });
  const flaggedField = h("label", { class: "popover-field popover-toggle" }, flagged, h("span", {}, t("alerts.flagged_only")));
  const hideTransfers = checkbox({ label: t("filters.hide_transfers"), onChange: (checked) => view.set({ hide_transfers: checked ? true : null }) });
  const hideTransfersField = h("label", { class: "popover-field popover-toggle" }, hideTransfers, h("span", {}, t("filters.hide_transfers")));
  const reset = h("button", { class: "btn btn-link", type: "button", onClick: () => view.reset(RESET_KEYS) }, t("common.reset"));
  const body = h("div", { class: "popover-form" }, field(t("categories.type"), typeHost), field(t("overview.card"), card.node), field(t("overview.category"), category.node), tagsField, flaggedField, hideTransfersField, h("div", { class: "popover-footer" }, reset));
  const popover = createPopover({ anchor: button, label: t("topbar.filters"), content: body, sheet: true });

  function drawType(extra = []) {
    const options = [{ value: null, text: t("common.all") }, ...transactionTypes(), ...extra];
    type = segmented(options, view.get().type, (value) => view.set({ type: value, category: null }));
    typeHost.replaceChildren(type.node);
  }

  function toggleTag(name) {
    const current = selectedTags(view.get());
    const next = current.includes(name) ? current.filter((item) => item !== name) : [...current, name];
    view.set({ tags: next.length > 0 ? next.join(TAG_SEPARATOR) : null });
  }

  function drawTags(values) {
    const chosen = selectedTags(values);
    tagsField.hidden = tagNames.length === 0;
    tagsHost.replaceChildren(
      ...tagNames.map((name) => h("button", { class: `tag-chip is-toggle${chosen.includes(name) ? " is-active" : ""}`, type: "button", "aria-pressed": String(chosen.includes(name)), onClick: () => toggleTag(name) }, name)),
    );
    mode.set(values.tag_mode);
  }

  function sync(values) {
    const count = activeFilterCount(values);
    badge.hidden = count === 0;
    badge.textContent = String(count);
    type.set(values.type);
    flagged.checked = values.flagged_only === true;
    hideTransfers.checked = values.hide_transfers === true;
    card.set(values.card_id);
    category.setItems(categoryOptions(categoriesFor(values.type)), values.category);
    drawTags(values);
  }

  async function loadOptions() {
    try {
      const [cards, transfers] = await Promise.all([api.get(CARDS_PATH), api.get(`${TRANSFERS_PATH}?limit=1`)]);
      card.setItems(cards.map(({ id, label }) => ({ value: id, text: label })));
      if (transfers.length > 0) {
        drawType([{ value: TRANSFER_TYPE, text: t("type.transfer") }]);
      }
    } catch (error) {
      notifyError(error);
    }
  }

  async function loadTags() {
    try {
      tagNames = (await api.get(TAGS_PATH)).map((tag) => tag.name);
      drawTags(view.get());
    } catch (error) {
      notifyError(error);
    }
  }

  button.addEventListener("click", () => {
    popover.toggle();
    loadTags();
  });
  drawType();
  const unsubscribe = view.subscribe(sync);
  sync(view.get());
  loadOptions();
  loadTags();

  function dispose() {
    unsubscribe();
    popover.dispose();
    card.dispose();
    category.dispose();
  }

  return { node: button, dispose };
}
