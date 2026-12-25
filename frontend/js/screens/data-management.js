import { setActions } from "../core/actions.js";
import { h, mount } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { createBackup } from "./data-backup.js";
import { createCards } from "./data-cards.js";
import { createRates } from "./data-rates.js";
import { createTotals } from "./data-totals.js";
import { createTransfer } from "./data-transfer.js";

export function render(container) {
  const totals = createTotals();
  const cards = createCards(totals.load);
  mount(container, cards.node, totals.node, createRates(), createTransfer(cards.load), createBackup());
  setActions({ primary: { label: t("card.add"), icon: "plus", onClick: cards.add } });
  cards.load();
}
