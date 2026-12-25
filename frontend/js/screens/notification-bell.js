import { h } from "../core/escape.js";
import { formatRelative } from "../core/format.js";
import { highlightEntity } from "../core/highlight.js";
import { t, tn } from "../core/i18n.js";
import { icon } from "../core/icons.js";
import { notificationIcon, notificationTarget, notificationText } from "../core/notification-text.js";
import { dismiss, dismissAll, markAllRead, markRead, notificationState, onNotifications } from "../core/notifications.js";
import { notifyError } from "../core/notify.js";
import { createPopover } from "../core/popover.js";
import { viennaNow } from "../core/transactions.js";

const BADGE_MAX = 9;
const DAY_LENGTH = 10;

function attempt(task) {
  task.catch(notifyError);
}

function badgeText(count) {
  return count > BADGE_MAX ? `${BADGE_MAX}+` : String(count);
}

export function createNotificationBell() {
  const badge = h("span", { class: "notif-badge", "aria-hidden": "true", hidden: true });
  const live = h("span", { class: "sr-only", "aria-live": "polite" });
  const button = h("button", { class: "topbar-icon-btn notif-bell", type: "button", "aria-haspopup": "dialog", "aria-expanded": "false", "aria-label": t("notif.title"), "data-tip": t("notif.title") }, icon("bell"), badge, live);
  const readAll = h("button", { class: "btn btn-link", type: "button", onClick: () => attempt(markAllRead()) }, t("notif.mark_all_read"));
  const list = h("div", { class: "notif-list" });
  const clear = h("button", { class: "btn btn-link", type: "button", onClick: () => attempt(dismissAll()) }, t("notif.dismiss_all"));
  const footer = h("footer", { class: "notif-foot" }, clear);
  const body = h("div", { class: "notif-panel" }, h("header", { class: "notif-head" }, h("h2", { class: "notif-title" }, t("notif.title")), readAll), list, footer);
  const popover = createPopover({ anchor: button, label: t("notif.title"), content: body, direction: "down", align: "end", sheet: true });

  function open(item) {
    const target = notificationTarget(item);
    popover.close();
    attempt(markRead(item.id));
    if (window.location.hash !== target.hash) {
      window.location.hash = target.hash;
    }
    highlightEntity(target.entity, target.block);
  }

  function row(item) {
    const unread = item.read_at === null;
    return h(
      "li",
      { class: `notif-row is-${item.severity}${unread ? " is-unread" : ""}` },
      h(
        "button",
        { class: "notif-main", type: "button", onClick: () => open(item) },
        h("span", { class: "notif-icon" }, icon(notificationIcon(item))),
        h("span", { class: "notif-body" }, h("span", { class: "notif-text" }, notificationText(item)), h("span", { class: "notif-time" }, formatRelative(item.created_at))),
        unread ? h("span", { class: "notif-dot", role: "img", "aria-label": t("notif.unread_dot") }) : null,
      ),
      h("button", { class: "notif-dismiss", type: "button", title: t("notif.dismiss"), "aria-label": t("notif.dismiss"), onClick: () => attempt(dismiss(item.id)) }, icon("close")),
    );
  }

  function group(titleKey, items) {
    return items.length === 0 ? null : h("section", { class: "notif-group" }, h("h3", { class: "notif-group-title" }, t(titleKey)), h("ul", { class: "notif-items" }, items.map(row)));
  }

  function renderList(items) {
    const today = viennaNow().slice(0, DAY_LENGTH);
    const recent = items.filter((item) => item.created_at.slice(0, DAY_LENGTH) === today);
    list.replaceChildren(
      ...(items.length === 0
        ? [h("p", { class: "notif-empty" }, t("notif.empty"))]
        : [group("notif.today", recent), group("notif.earlier", items.filter((item) => !recent.includes(item)))].filter(Boolean)),
    );
    footer.hidden = items.length === 0;
  }

  function render({ items, unread_count: unread }) {
    badge.hidden = unread === 0;
    badge.textContent = badgeText(unread);
    live.textContent = unread === 0 ? "" : tn("notif.unread", unread);
    readAll.hidden = unread === 0;
    renderList(items);
    if (popover.isOpen() && !popover.panel.contains(document.activeElement)) {
      popover.panel.focus({ preventScroll: true });
    }
  }

  button.addEventListener("click", popover.toggle);
  const stop = onNotifications(render);
  render(notificationState());

  function dispose() {
    stop();
    popover.dispose();
  }

  return { node: button, dispose };
}
