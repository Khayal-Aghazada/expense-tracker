import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { createPopover } from "../core/popover.js";

const INITIALS_LENGTH = 2;

function initialsOf(user) {
  const words = (user.full_name ?? "").split(/\s+/).filter(Boolean);
  const letters = words.length > 0 ? words.slice(0, INITIALS_LENGTH).map((word) => word[0]).join("") : user.email.slice(0, INITIALS_LENGTH);
  return letters.toUpperCase();
}

export function createUserMenu({ user, onSignOut }) {
  const avatar = h("button", { class: "avatar-btn", type: "button", "data-tip": t("topbar.account_menu"), "aria-haspopup": "dialog", "aria-expanded": "false", "aria-label": t("topbar.account_menu") }, initialsOf(user));
  const close = () => popover.close();
  const body = h(
    "div",
    { class: "user-menu" },
    h("div", { class: "user-menu-head" }, user.full_name ? h("strong", {}, user.full_name) : null, h("span", { class: "user-menu-email" }, user.email)),
    h("a", { class: "user-menu-item", href: "#/account", onClick: close }, t("topbar.account")),
    h("button", { class: "user-menu-item is-danger", type: "button", onClick: onSignOut }, t("topbar.sign_out")),
  );
  const popover = createPopover({ anchor: avatar, label: t("topbar.account_menu"), content: body, direction: "up", align: "start", sheet: true });
  avatar.addEventListener("click", popover.toggle);
  return { node: avatar, dispose: popover.dispose };
}
