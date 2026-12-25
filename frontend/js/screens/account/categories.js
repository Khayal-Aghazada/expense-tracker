import { api } from "../../api.js";
import { categoryLabel, loadCategories } from "../../core/categories.js";
import { confirmDialog } from "../../core/dialog.js";
import { h } from "../../core/escape.js";
import { control, withBusy } from "../../core/field.js";
import { t } from "../../core/i18n.js";
import { iconButton } from "../../core/icon-button.js";
import { notifyError, notifySuccess } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { state } from "../../core/state.js";
import { TYPE_KEYS } from "../../core/transactions.js";

const CATEGORIES_PATH = "/api/categories";
const PROTECTED_NAME = "Other";
const MAX_NAME_LENGTH = 32;

export function render() {
  let dragged = null;
  const lists = h("div", { class: "category-groups" });
  const type = control("select", { "aria-label": t("categories.type") }, Object.entries(TYPE_KEYS).map(([value, key]) => h("option", { value }, t(key))));
  const name = control("input", { type: "text", maxlength: MAX_NAME_LENGTH, placeholder: t("categories.name"), "aria-label": t("categories.name") });
  const add = h("button", { class: "btn", type: "submit" }, t("categories.add"));
  const form = h("form", { class: "category-form" }, type, name, add);
  form.addEventListener("submit", onAdd);

  function draw() {
    lists.replaceChildren(...Object.entries(TYPE_KEYS).map(([kind, key]) => group(kind, key)));
  }

  function group(kind, key) {
    const items = state.categories.filter((item) => item.type === kind);
    return h("div", { class: "category-group" }, h("h3", { class: "field-label" }, t(key)), h("div", { class: "category-chips" }, items.map(chip)));
  }

  function chip(item) {
    const remove = item.name === PROTECTED_NAME ? null : iconButton("close", t("categories.remove"), () => onRemove(item), "is-danger");
    const element = h("span", { class: "category-chip", draggable: "true" }, categoryLabel(item.name), remove);
    element.addEventListener("dragstart", (event) => {
      dragged = item;
      event.dataTransfer.effectAllowed = "move";
      element.classList.add("is-dragging");
    });
    element.addEventListener("dragend", () => element.classList.remove("is-dragging"));
    element.addEventListener("dragover", (event) => {
      if (dragged && dragged.type === item.type && dragged.id !== item.id) {
        event.preventDefault();
      }
    });
    element.addEventListener("drop", (event) => {
      event.preventDefault();
      onMove(item);
    });
    return element;
  }

  async function onMove(target) {
    const source = dragged;
    dragged = null;
    if (!source || source.type !== target.type || source.id === target.id) {
      return;
    }
    const ids = state.categories.filter((item) => item.type === target.type && item.id !== source.id).map((item) => item.id);
    ids.splice(ids.indexOf(target.id), 0, source.id);
    try {
      await api.put(`${CATEGORIES_PATH}/order`, { type: target.type, ids });
      await refresh();
    } catch (error) {
      notifyError(error);
    }
  }

  async function refresh() {
    await loadCategories(state.user);
    draw();
  }

  async function onAdd(event) {
    event.preventDefault();
    await withBusy(add, async () => {
      try {
        await api.post(CATEGORIES_PATH, { type: type.value, name: name.value.trim() });
        name.value = "";
        notifySuccess(t("categories.added"));
        await refresh();
      } catch (error) {
        notifyError(error);
      }
    });
  }

  async function onRemove(item) {
    if (!(await confirmDialog(t("categories.confirm_remove", { name: item.name }), t("categories.remove")))) {
      return;
    }
    try {
      await api.del(`${CATEGORIES_PATH}/${item.id}`);
      notifySuccess(t("categories.removed"));
      await refresh();
    } catch (error) {
      notifyError(error);
    }
  }

  draw();
  return card(t("categories.title"), h("p", { class: "muted" }, t("categories.hint")), lists, form);
}
