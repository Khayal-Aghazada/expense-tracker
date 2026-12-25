import { DEFAULT_PERIOD } from "./period.js";

const STORAGE_PREFIX = "view.";
const DEFAULTS = {
  overview: { period: DEFAULT_PERIOD, search: null, type: null, category: null, card_id: null, tags: null, tag_mode: "any", flagged_only: null, hide_transfers: null },
  reports: { period: DEFAULT_PERIOD },
};
const stores = new Map();

function read(name) {
  try {
    return { ...DEFAULTS[name], ...JSON.parse(localStorage.getItem(`${STORAGE_PREFIX}${name}`)) };
  } catch {
    return { ...DEFAULTS[name] };
  }
}

function write(name, value) {
  try {
    localStorage.setItem(`${STORAGE_PREFIX}${name}`, JSON.stringify(value));
  } catch {
    return;
  }
}

function createStore(name) {
  let value = read(name);
  const listeners = new Set();

  function replace(next) {
    value = next;
    write(name, value);
    listeners.forEach((listener) => listener(value));
  }

  return {
    get: () => value,
    set: (patch) => replace({ ...value, ...patch }),
    reset: (keys) => replace({ ...value, ...Object.fromEntries(keys.map((key) => [key, DEFAULTS[name][key]])) }),
    subscribe(listener) {
      listeners.add(listener);
      return () => listeners.delete(listener);
    },
  };
}

export function screenView(name) {
  if (!stores.has(name)) {
    stores.set(name, createStore(name));
  }
  return stores.get(name);
}
