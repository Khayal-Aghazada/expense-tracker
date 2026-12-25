import { api } from "../../api.js";
import { formatVienna } from "../../core/datetime.js";
import { confirmDialog } from "../../core/dialog.js";
import { h } from "../../core/escape.js";
import { t } from "../../core/i18n.js";
import { iconButton } from "../../core/icon-button.js";
import { deviceLabel } from "../../core/user-agent.js";
import { notifyError, notifySuccess } from "../../core/notify.js";
import { card, loadInto } from "../../core/section.js";
import { setUser } from "../../core/state.js";

const SESSIONS_PATH = "/api/account/sessions";

export function render() {
  const list = h("div", { class: "session-list" });
  const signOutAll = h("button", { class: "btn btn-danger", type: "button", onClick: revokeAll }, t("sessions.sign_out_all"));
  const root = card(t("sessions.title"), list, h("div", { class: "form-actions" }, signOutAll));

  function load() {
    return loadInto(list, () => api.get(SESSIONS_PATH), buildList);
  }

  async function revoke(session) {
    try {
      await api.del(`${SESSIONS_PATH}/${session.family_id}`);
      if (session.is_current) {
        setUser(null);
        return;
      }
      notifySuccess(t("sessions.signed_out"));
      await load();
    } catch (error) {
      notifyError(error);
    }
  }

  async function revokeAll() {
    if (!(await confirmDialog(t("sessions.confirm_all"), t("sessions.sign_out_all")))) {
      return;
    }
    signOutAll.disabled = true;
    try {
      await api.del(SESSIONS_PATH);
      setUser(null);
    } catch (error) {
      notifyError(error);
      signOutAll.disabled = false;
    }
  }

  function buildRow(session) {
    return h(
      "div",
      { class: "session-row" },
      h(
        "div",
        { class: "session-main" },
        h("div", { class: "session-device", title: session.user_agent ?? "" }, deviceLabel(session.user_agent), session.is_current ? h("span", { class: "chip is-upcoming" }, t("sessions.current")) : null),
        h("div", { class: "session-meta" }, t("sessions.meta", { created: formatVienna(session.created_at), used: formatVienna(session.last_used_at) })),
      ),
      iconButton("close", t("sessions.sign_out"), () => revoke(session), "is-danger"),
    );
  }

  function buildList(sessions) {
    return h("div", {}, sessions.length ? sessions.map(buildRow) : h("p", { class: "muted" }, t("sessions.empty")));
  }

  load();
  return root;
}
