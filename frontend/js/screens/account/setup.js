import { h } from "../../core/escape.js";
import { t } from "../../core/i18n.js";
import { card } from "../../core/section.js";
import { restartOnboarding } from "../onboarding.js";

export function render() {
  return card(t("onboarding.setup_title"), h("p", { class: "muted" }, t("onboarding.setup_hint")), h("div", { class: "form-actions" }, h("button", { class: "btn", type: "button", onClick: restartOnboarding }, t("onboarding.run_again"))));
}
