const DB_NAME = "expense-tracker-ui";
const STORE = "background";
const KEY = "photo";
const BLUR_KEY = "background-blur";
const BG_CLASS = "has-bg-photo";
const BG_VARIABLE = "--bg-photo";
const BLUR_VARIABLE = "--bg-blur";
const MAX_FILE_BYTES = 15 * 1024 * 1024;
const MAX_SIDE = 2000;
const JPEG_QUALITY = 0.85;
const DEFAULT_BLUR = 16;

export const BLUR_MIN = 0;
export const BLUR_MAX = 40;

let objectUrl = null;

function openDb() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function run(mode, action) {
  const db = await openDb();
  return new Promise((resolve, reject) => {
    const request = action(db.transaction(STORE, mode).objectStore(STORE));
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

function show(blob) {
  const root = document.documentElement;
  if (objectUrl) URL.revokeObjectURL(objectUrl);
  objectUrl = blob ? URL.createObjectURL(blob) : null;
  if (objectUrl) root.style.setProperty(BG_VARIABLE, `url("${objectUrl}")`);
  else root.style.removeProperty(BG_VARIABLE);
  root.classList.toggle(BG_CLASS, Boolean(objectUrl));
}

async function downscale(file) {
  const bitmap = await createImageBitmap(file);
  const ratio = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * ratio);
  canvas.height = Math.round(bitmap.height * ratio);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error("image"))), "image/jpeg", JPEG_QUALITY),
  );
}

export function getBlur() {
  try {
    const value = Number(localStorage.getItem(BLUR_KEY));
    return localStorage.getItem(BLUR_KEY) !== null && value >= BLUR_MIN && value <= BLUR_MAX ? value : DEFAULT_BLUR;
  } catch {
    return DEFAULT_BLUR;
  }
}

export function setBlur(value) {
  document.documentElement.style.setProperty(BLUR_VARIABLE, `${value}px`);
  try {
    localStorage.setItem(BLUR_KEY, String(value));
  } catch {
    return;
  }
}

export function hasBackground() {
  return document.documentElement.classList.contains(BG_CLASS);
}

export async function setBackground(file) {
  if (!file.type.startsWith("image/") || file.size > MAX_FILE_BYTES) throw new Error("image");
  const blob = await downscale(file);
  await run("readwrite", (store) => store.put(blob, KEY));
  show(blob);
}

export async function clearBackground() {
  await run("readwrite", (store) => store.delete(KEY));
  show(null);
}

export async function installBackground() {
  setBlur(getBlur());
  try {
    const blob = await run("readonly", (store) => store.get(KEY));
    if (blob) show(blob);
  } catch {
    show(null);
  }
}
