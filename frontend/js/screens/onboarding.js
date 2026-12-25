import { api } from "../api.js";
import { h } from "../core/escape.js";
import { onLanguageChange, t } from "../core/i18n.js";
import { notifyError } from "../core/notify.js";
import { state } from "../core/state.js";
import { balanceStep, cardStep, doneStep, transactionStep, welcomeStep } from "./onboarding-steps.js";

const BASE_PATH = "/api/account/onboarding";
const CARDS_PATH = "/api/cards";
const STEP_COUNT = 4;
const APP_ROOT_ID = "app";
const TITLE_ID = "onboarding-title";
const DESTINATIONS = { recurring: "#/overview", goal: "#/future-spendings", import: "#/data-management" };

let current = null;
let finishHandler = () => {};

export function configureOnboarding({ onFinish }) {
  finishHandler = onFinish;
}

export function hideOnboarding() {
  current?.close();
}

export async function showOnboarding() {
  if (current) {
    return;
  }
  const wizard = createWizard();
  current = wizard;
  await wizard.start();
}

export async function restartOnboarding() {
  try {
    const restarted = await api.post(`${BASE_PATH}/restart`);
    Object.assign(state.user, { onboarding_completed: restarted.completed, onboarding_step: restarted.step });
    await showOnboarding();
  } catch (error) {
    notifyError(error);
  }
}

export function setupButton() {
  return h("button", { class: "btn btn-ghost", type: "button", onClick: restartOnboarding }, t("onboarding.run_setup"));
}

function createWizard() {
  const ctx = { currency: state.user.preferred_currency, cards: [], card: null, transaction: null, redraw: () => draw(), afterAdvance: null };
  const appRoot = document.getElementById(APP_ROOT_ID);
  let index = Math.min(Math.max(state.user.onboarding_step, 1), STEP_COUNT) - 1;
  let step = null;
  let busy = false;

  const label = h("span", { class: "onboarding-step-label" });
  const skip = h("button", { class: "onboarding-skip", type: "button", onClick: () => run(() => finish("skip")) }, t("onboarding.skip"));
  const progress = h("div", { class: "onboarding-progress", role: "progressbar", "aria-valuemin": 1, "aria-valuemax": STEP_COUNT }, Array.from({ length: STEP_COUNT }, () => h("span", { class: "onboarding-segment" })));
  const title = h("h2", { class: "card-title", id: TITLE_ID });
  const hint = h("p", { class: "muted onboarding-hint" });
  const body = h("div", { class: "onboarding-body" });
  const message = h("p", { class: "form-message", role: "alert" });
  const primary = h("button", { class: "btn onboarding-primary", type: "button", onClick: () => run(advance) });
  const overlay = h(
    "div",
    { class: "onboarding", role: "dialog", "aria-modal": "true", "aria-labelledby": TITLE_ID },
    h("div", { class: "onboarding-panel" }, h("div", { class: "onboarding-top" }, label, skip), progress, title, hint, body, message, primary),
  );

  function shortcuts() {
    return [
      { label: t("onboarding.shortcut_recurring"), onClick: () => run(() => finish("complete", DESTINATIONS.recurring)) },
      { label: t("onboarding.shortcut_goal"), onClick: () => run(() => finish("complete", DESTINATIONS.goal)) },
      { label: t("onboarding.shortcut_import"), onClick: () => run(() => finish("complete", DESTINATIONS.import)) },
    ];
  }

  function build() {
    return [welcomeStep, cardStep, (context) => (context.transaction ? balanceStep(context) : transactionStep(context)), (context) => doneStep(context, shortcuts())][index](ctx);
  }

  function draw() {
    step = build();
    label.textContent = t("onboarding.step_of", { step: index + 1, total: STEP_COUNT });
    progress.setAttribute("aria-valuenow", index + 1);
    progress.setAttribute("aria-label", label.textContent);
    [...progress.children].forEach((segment, position) => segment.classList.toggle("is-reached", position <= index));
    title.textContent = step.title;
    hint.textContent = step.hint;
    primary.textContent = step.primary;
    message.textContent = "";
    body.replaceChildren(...step.nodes);
    step.focus?.focus();
  }

  function setBusy(value) {
    busy = value;
    primary.disabled = value;
    skip.disabled = value;
  }

  async function run(task) {
    if (busy) {
      return;
    }
    setBusy(true);
    message.textContent = "";
    try {
      await task();
    } catch (error) {
      message.textContent = error.message;
    } finally {
      setBusy(false);
    }
  }

  async function advance() {
    if (!(await step.submit())) {
      return;
    }
    if (index === STEP_COUNT - 1) {
      await finish("complete");
      return;
    }
    await api.post(`${BASE_PATH}/step`, { step: index + 2 });
    state.user.onboarding_step = index + 2;
    index += 1;
    draw();
    ctx.afterAdvance?.();
    ctx.afterAdvance = null;
  }

  async function finish(action, destination) {
    await api.post(`${BASE_PATH}/${action}`);
    state.user.onboarding_completed = true;
    close();
    if (destination && window.location.hash !== destination) {
      window.location.hash = destination;
    } else {
      finishHandler();
    }
  }

  function onKeyDown(event) {
    if (event.key === "Enter" && !event.isComposing && !["BUTTON", "TEXTAREA", "A"].includes(event.target.tagName)) {
      event.preventDefault();
      run(advance);
    }
  }

  function close() {
    overlay.remove();
    appRoot.inert = false;
    current = null;
  }

  async function start() {
    appRoot.inert = true;
    overlay.addEventListener("keydown", onKeyDown);
    document.body.append(overlay);
    ctx.cards = await api.get(CARDS_PATH).catch(() => []);
    if (current) {
      draw();
    }
  }

  return { start, close, redraw: () => step && draw() };
}

onLanguageChange(() => current?.redraw());
