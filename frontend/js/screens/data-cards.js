import { api } from "../api.js";
import { confirmDialog } from "../core/dialog.js";
import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { formatMajor } from "../core/format.js";
import { iconButton, setIconButton } from "../core/icon-button.js";
import { icon } from "../core/icons.js";
import { notifyError } from "../core/notify.js";
import { dragHandle, sortable } from "../core/sortable.js";
import { openCardForm } from "./card-form.js";
import { setupButton } from "./onboarding.js";

const CARDS_PATH = "/api/cards";
const MASKED_PREFIX = "•••• •••• •••• ";
const MASK_DIGITS = 4;
const DIGIT_GROUP = /(\d{4})(?=\d)/g;

function groupDigits(number) {
  return number.replace(/\s/g, "").replace(DIGIT_GROUP, "$1 ");
}

function numberRow(card) {
  if (card.number_masked == null) {
    return h("div", { class: "bank-number is-empty" }, t("cards.no_number"));
  }
  const masked = `${MASKED_PREFIX}${card.number_masked.slice(-MASK_DIGITS)}`;
  const text = h("span", { class: "bank-number-text" }, masked);
  let revealed = false;
  const toggle = iconButton("eyeopen", t("cards.show_number"), async () => {
    try {
      text.textContent = revealed ? masked : groupDigits((await api.get(`${CARDS_PATH}/${card.id}/number`)).number);
      revealed = !revealed;
      setIconButton(toggle, revealed ? "eyeclose" : "eyeopen", revealed ? t("cards.hide_number") : t("cards.show_number"));
    } catch (error) {
      notifyError(error);
    }
  });
  return h("div", { class: "bank-number" }, text, toggle);
}

function tile(card, handlers) {
  return h(
    "article",
    { class: `bank-card is-${card.currency.toLowerCase()}`, "data-id": card.id },
    h(
      "div",
      { class: "bank-top" },
      dragHandle(),
      h("span", { class: "bank-label", title: card.label }, card.label),
      h("div", { class: "bank-actions" }, iconButton("edit", t("common.edit"), () => handlers.edit(card)), iconButton("trash", t("common.delete"), () => handlers.remove(card), "is-danger")),
      h("span", { class: "chip bank-currency" }, card.currency),
    ),
    numberRow(card),
    h("div", { class: "bank-bottom" }, h("div", { class: "bank-amount" }, h("span", { class: "bank-caption" }, t("card.balance")), h("span", { class: "bank-balance" }, formatMajor(Number(card.amount))))),
  );
}

function addTile(handlers) {
  return h("button", { class: "bank-card bank-add", type: "button", onClick: handlers.add }, icon("plus"), h("span", {}, t("card.add")));
}

export function createCards(onChange) {
  const grid = h("div", { class: "bank-grid" });
  const empty = h("div", { class: "empty-state", hidden: true }, h("p", {}, t("onboarding.empty_cards")), setupButton());
  const node = h("section", { class: "section-block" }, h("h2", { class: "card-title section-title" }, t("cards.title")), empty, grid);
  const handlers = {
    add: () => openCardForm({ onSubmit: async (payload) => save(api.post(CARDS_PATH, payload)) }),
    edit: (card) => openCardForm({ card, onSubmit: async (payload) => save(api.patch(`${CARDS_PATH}/${card.id}`, payload)) }),
    remove,
  };

  function draw(cards) {
    grid.replaceChildren(...cards.map((card) => tile(card, handlers)), addTile(handlers));
    empty.hidden = cards.length > 0;
  }

  async function load() {
    grid.classList.add("is-loading");
    try {
      draw(await api.get(CARDS_PATH));
    } catch (error) {
      notifyError(error);
      draw([]);
    } finally {
      grid.classList.remove("is-loading");
    }
    onChange();
  }

  async function save(request) {
    await request;
    await load();
  }

  async function remove(card) {
    if (!(await confirmDialog(t("cards.confirm_delete"), t("cards.delete_title")))) {
      return;
    }
    try {
      await save(api.del(`${CARDS_PATH}/${card.id}`));
    } catch (error) {
      notifyError(error);
    }
  }

  async function reorder(ids) {
    try {
      draw(await api.put(`${CARDS_PATH}/order`, { ids: ids.filter(Boolean).map(Number) }));
    } catch (error) {
      notifyError(error);
      await load();
    }
  }

  sortable(grid, null, reorder);
  return { node, load, add: handlers.add };
}
