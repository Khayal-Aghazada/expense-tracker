import { api } from "./api.js";
import { h, mount } from "./core/escape.js";
import { onLanguageChange, setLanguage, t } from "./core/i18n.js";
import { installFavicon, logoMark } from "./core/logo.js";
import { installShortcuts } from "./core/shortcuts.js";
import { installTheme } from "./core/theme.js";
import { onUserChange, setUser, state } from "./core/state.js";
import { createRouter } from "./router.js";
import * as account from "./screens/account.js";
import * as calendar from "./screens/calendar.js";
import * as debts from "./screens/debts.js";
import * as dataManagement from "./screens/data-management.js";
import * as goals from "./screens/goals.js";
import * as login from "./screens/login.js";
import * as overview from "./screens/overview.js";
import * as reports from "./screens/reports.js";
import { loadCategories } from "./core/categories.js";
import { startNotifications, stopNotifications } from "./core/notifications.js";
import { setActions } from "./core/actions.js";
import { icon } from "./core/icons.js";
import { createFab } from "./screens/fab.js";
import { configureOnboarding, hideOnboarding, showOnboarding } from "./screens/onboarding.js";
import { createTopbar } from "./screens/topbar.js";
import { createUserMenu } from "./screens/user-menu.js";

const MENU = [
  { path: "overview", label: "nav.overview", icon: "overview", view: "overview", dated: true },
  { path: "calendar", label: "nav.calendar", icon: "calendar" },
  { path: "future-spendings", label: "nav.future_spendings", icon: "goals" },
  { path: "debts", label: "nav.debts", icon: "debts" },
  { path: "reports", label: "nav.reports", icon: "reports", view: "reports" },
  { path: "data-management", label: "nav.data_management", icon: "data" },
  { path: "account", label: "nav.account", icon: "account" },
];

const routes = {
  login: { screen: login, public: true },
  "verify-email": { screen: login, public: true },
  overview: { screen: overview, public: false },
  calendar: { screen: calendar, public: false },
  "future-spendings": { screen: goals, public: false },
  debts: { screen: debts, public: false },
  reports: { screen: reports, public: false },
  "data-management": { screen: dataManagement, public: false },
  account: { screen: account, public: false },
};

const root = document.getElementById("app");
let router = null;

installFavicon();
installTheme();
installShortcuts();

async function signOut() {
  await api.post("/api/auth/logout").catch(() => null);
  setUser(null);
}

function navLink(item, activePath) {
  const active = item.path === activePath ? " is-active" : "";
  return h("a", { class: `nav-link${active}`, href: `#/${item.path}`, "data-tip": t(item.label), "aria-label": t(item.label) }, icon(item.icon));
}

function privateLayout(activePath) {
  const item = MENU.find((entry) => entry.path === activePath);
  const topbar = createTopbar({ title: t(item.label), view: item.view, dated: item.dated });
  const fab = createFab();
  const userMenu = createUserMenu({ user: state.user, onSignOut: signOut });
  const screen = h("div", { class: "screen" });
  const content = h("main", { class: "content" }, topbar.node, screen);
  const sidebar = h(
    "aside",
    { class: "sidebar" },
    h("div", { class: "brand", role: "img", "aria-label": t("app.name") }, logoMark()),
    h("nav", { class: "nav", "aria-label": t("topbar.main_menu") }, MENU.map((entry) => navLink(entry, activePath))),
    userMenu.node,
  );
  mount(root, h("div", { class: "shell" }, sidebar, content, fab.node));
  return {
    screen,
    dispose() {
      topbar.dispose();
      userMenu.dispose();
      fab.dispose();
      setActions();
    },
  };
}

function publicLayout() {
  const page = h("div", { class: "auth-page" });
  mount(root, page);
  return page;
}

function show(route, params, sub) {
  if (route.public) {
    return route.screen.render(publicLayout(), params);
  }
  const layout = privateLayout(route.path);
  const disposeScreen = route.screen.render(layout.screen, params, sub);
  return () => {
    disposeScreen?.();
    layout.dispose();
  };
}

async function boot() {
  router = createRouter({ routes, isAuthenticated: () => state.user !== null, show });
  onUserChange((user) => setLanguage(user?.language));
  configureOnboarding({ onFinish: router.refresh });
  onUserChange(async (user) => {
    await loadCategories(user);
    router.refresh();
    if (user) {
      startNotifications();
    } else {
      stopNotifications();
    }
    if (!user) {
      hideOnboarding();
    } else if (!user.onboarding_completed) {
      showOnboarding();
    }
  });
  onLanguageChange(router.refresh);
  try {
    setUser(await api.get("/api/auth/me"));
  } catch {
    setUser(null);
  }
}

boot();
