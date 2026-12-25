const listeners = new Set();

export const state = { user: null, categories: [] };

export function setUser(user) {
  state.user = user;
  listeners.forEach((listener) => listener(user));
}

export function onUserChange(listener) {
  listeners.add(listener);
}
