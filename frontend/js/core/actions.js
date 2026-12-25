const listeners = new Set();
let current = { primary: null, secondary: [] };

export function setActions({ primary = null, secondary = [] } = {}) {
  current = { primary, secondary };
  listeners.forEach((listener) => listener(current));
}

export function getActions() {
  return current;
}

export function onActionsChange(listener) {
  listeners.add(listener);
  listener(current);
  return () => listeners.delete(listener);
}
