import { confirmDialog } from "./core/dialog.js";
import { t } from "./core/i18n.js";
import { hasUnsaved } from "./core/unsaved.js";

const LOGIN_PATH = "login";
const DEFAULT_PATH = "overview";

export function parseHash(hash) {
  const [location, query = ""] = hash.replace(/^#\/?/, "").split("?");
  const [path, ...rest] = location.split("/");
  return { path, sub: rest.join("/"), params: new URLSearchParams(query) };
}

function resolve(routes, hash, authenticated) {
  const { path, sub, params } = parseHash(hash);
  const route = routes[path];
  if (!route || (path === LOGIN_PATH && authenticated)) {
    return { redirect: authenticated ? DEFAULT_PATH : LOGIN_PATH };
  }
  if (!route.public && !authenticated) {
    return { redirect: LOGIN_PATH };
  }
  return { route: { ...route, path }, params, sub };
}

export function createRouter({ routes, isAuthenticated, show }) {
  let dispose = null;
  let shownHash = window.location.hash;

  function refresh() {
    const target = resolve(routes, window.location.hash, isAuthenticated());
    if (target.redirect) {
      dispose?.();
      dispose = null;
      window.location.replace(`#/${target.redirect}`);
      return;
    }
    dispose?.();
    dispose = show(target.route, target.params, target.sub) ?? null;
    shownHash = window.location.hash;
  }

  async function onHashChange() {
    if (window.location.hash === shownHash) {
      return;
    }
    if (hasUnsaved() && !(await confirmDialog(t("unsaved.message"), t("unsaved.title")))) {
      window.history.replaceState(null, "", shownHash || `#/${DEFAULT_PATH}`);
      return;
    }
    refresh();
  }

  window.addEventListener("hashchange", onHashChange);
  return { refresh };
}
