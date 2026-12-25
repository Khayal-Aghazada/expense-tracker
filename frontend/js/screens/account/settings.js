import { api } from "../../api.js";
import { BLUR_MAX, BLUR_MIN, clearBackground, getBlur, hasBackground, setBackground, setBlur } from "../../core/background.js";
import { h } from "../../core/escape.js";
import { LANGUAGES, getLanguage, setLanguage, t } from "../../core/i18n.js";
import { notifyError } from "../../core/notify.js";
import { segmented } from "../../core/segmented.js";
import { card } from "../../core/section.js";
import { state } from "../../core/state.js";
import { getMode, setMode } from "../../core/theme.js";

const PROFILE_PATH = "/api/account/profile";
const THEMES = ["dark", "light", "system"];

function languageSelect() {
  const select = h(
    "select",
    { class: "pill-input", "aria-label": t("topbar.language") },
    LANGUAGES.map((code) => h("option", { value: code, selected: code === getLanguage() }, t(`language.${code}`))),
  );
  select.addEventListener("change", async () => {
    try {
      state.user.language = (await api.patch(PROFILE_PATH, { language: select.value })).language;
      setLanguage(state.user.language);
    } catch (error) {
      select.value = getLanguage();
      notifyError(error);
    }
  });
  return select;
}

function field(label, control) {
  return h("div", { class: "popover-field" }, h("span", { class: "field-label" }, label), control);
}

function backgroundControl() {
  const input = h("input", { type: "file", accept: "image/*", hidden: true });
  const remove = h("button", { class: "btn btn-ghost", type: "button" }, t("background.remove"));
  const blur = h("input", { class: "range-input", type: "range", min: BLUR_MIN, max: BLUR_MAX, value: getBlur(), "aria-label": t("background.blur") });
  const sync = () => {
    remove.hidden = !hasBackground();
    blur.hidden = !hasBackground();
  };
  const guard = (action) => async () => {
    try {
      await action();
      sync();
    } catch (error) {
      notifyError(error);
    }
  };
  input.addEventListener("change", guard(() => setBackground(input.files[0])));
  remove.addEventListener("click", guard(clearBackground));
  blur.addEventListener("input", () => setBlur(Number(blur.value)));
  const choose = h("button", { class: "btn", type: "button", onClick: () => input.click() }, t("background.upload"));
  sync();
  return h("div", { class: "background-control" }, choose, remove, blur, input);
}

export function render() {
  const theme = segmented(THEMES.map((value) => ({ value, text: t(`theme.${value}`) })), getMode(), setMode);
  return card(
    t("account.settings.title"),
    field(t("theme.title"), theme.node),
    field(t("background.title"), backgroundControl()),
    field(t("topbar.language"), languageSelect()),
  );
}
