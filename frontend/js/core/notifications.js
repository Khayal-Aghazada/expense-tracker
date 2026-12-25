import { api, onWrite } from "../api.js";

const PATH = "/api/notifications";
const POLL_MS = 60000;
const WRITE_DEBOUNCE_MS = 400;
const listeners = new Set();
let snapshot = { items: [], unread_count: 0 };
let poller = null;
let pending = null;
let detach = [];

function publish(next) {
  snapshot = next;
  listeners.forEach((listener) => listener(snapshot));
}

export function notificationState() {
  return snapshot;
}

export function onNotifications(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export async function refreshNotifications() {
  try {
    publish(await api.get(PATH));
  } catch {
    return;
  }
}

function refreshIfVisible() {
  if (!document.hidden) {
    refreshNotifications();
  }
}

function refreshSoon() {
  clearTimeout(pending);
  pending = setTimeout(refreshIfVisible, WRITE_DEBOUNCE_MS);
}

export function startNotifications() {
  stopNotifications();
  refreshNotifications();
  poller = setInterval(refreshIfVisible, POLL_MS);
  document.addEventListener("visibilitychange", refreshIfVisible);
  window.addEventListener("focus", refreshIfVisible);
  detach = [onWrite(refreshSoon), () => document.removeEventListener("visibilitychange", refreshIfVisible), () => window.removeEventListener("focus", refreshIfVisible)];
}

export function stopNotifications() {
  clearInterval(poller);
  clearTimeout(pending);
  detach.forEach((release) => release());
  detach = [];
  publish({ items: [], unread_count: 0 });
}

async function act(path, optimistic) {
  publish(optimistic(snapshot));
  try {
    await api.post(`${PATH}${path}`, {});
  } finally {
    await refreshNotifications();
  }
}

const withoutItem = (id) => (state) => ({ items: state.items.filter((item) => item.id !== id), unread_count: state.items.filter((item) => item.id !== id && item.read_at === null).length });
const markedRead = (id) => (state) => {
  const items = state.items.map((item) => (item.id === id && item.read_at === null ? { ...item, read_at: new Date().toISOString() } : item));
  return { items, unread_count: items.filter((item) => item.read_at === null).length };
};

export const markRead = (id) => act(`/${id}/read`, markedRead(id));
export const dismiss = (id) => act(`/${id}/dismiss`, withoutItem(id));
export const markAllRead = () => act("/read-all", (state) => ({ items: state.items.map((item) => ({ ...item, read_at: item.read_at ?? new Date().toISOString() })), unread_count: 0 }));
export const dismissAll = () => act("/dismiss-all", () => ({ items: [], unread_count: 0 }));
