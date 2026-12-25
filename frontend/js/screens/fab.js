import { onActionsChange } from "../core/actions.js";
import { h } from "../core/escape.js";
import { icon } from "../core/icons.js";
import { createPopover } from "../core/popover.js";

export function createFab() {
  const button = h("button", { class: "fab", type: "button", "aria-expanded": "false" }, icon("plus"));
  const node = h("div", { class: "fab-wrap" }, button);
  let items = [];
  let popover = null;

  function run(item) {
    popover.close();
    item.onClick();
  }

  function entry(item) {
    return h("button", { class: "user-menu-item menu-entry", type: "button", onClick: () => run(item) }, icon(item.icon), h("span", {}, item.label));
  }

  function press() {
    return items.length === 1 ? items[0].onClick() : popover.toggle();
  }

  const stop = onActionsChange(({ primary, secondary }) => {
    popover?.dispose();
    items = primary ? [primary, ...secondary] : [];
    node.hidden = items.length === 0;
    if (items.length === 0) {
      return;
    }
    button.setAttribute("aria-label", primary.label);
    button.toggleAttribute("aria-haspopup", items.length > 1);
    popover = createPopover({ anchor: button, label: primary.label, content: h("div", { class: "user-menu" }, items.map(entry)), direction: "up", align: "end", sheet: true });
  });
  button.addEventListener("click", press);

  function dispose() {
    stop();
    popover?.dispose();
  }

  return { node, dispose };
}
