import { t } from "./core/i18n.js";
import { setUser } from "./core/state.js";

const CSRF_COOKIE = "csrf_token";
const CSRF_HEADER = "X-CSRF-Token";
const CSRF_PATH = "/api/auth/csrf";
const NOTIFICATIONS_PATH = "/api/notifications";
const REFRESH_PATH = "/api/auth/refresh";
const SAFE_METHODS = new Set(["GET", "HEAD"]);
const NO_REFRESH_PATHS = new Set([CSRF_PATH, REFRESH_PATH, "/api/auth/login", "/api/auth/register", "/api/auth/verify-email"]);

const FALLBACK_CODE = "request_failed";
const NETWORK_CODE = "network";

export class ApiError extends Error {
  constructor(status, code) {
    super(t(`error.${code}`));
    this.status = status;
    this.code = code;
  }
}

let refreshing = null;

function readCookie(name) {
  const entry = document.cookie.split("; ").find((part) => part.startsWith(`${name}=`));
  return entry ? decodeURIComponent(entry.slice(name.length + 1)) : null;
}

function encode(body) {
  return body instanceof Blob ? { type: body.type || "application/octet-stream", payload: body } : { type: "application/json", payload: JSON.stringify(body) };
}

function send(method, path, body) {
  const headers = {};
  let payload;
  if (body !== undefined) {
    const encoded = encode(body);
    headers["Content-Type"] = encoded.type;
    payload = encoded.payload;
  }
  if (!SAFE_METHODS.has(method)) {
    headers[CSRF_HEADER] = readCookie(CSRF_COOKIE) ?? "";
  }
  return fetch(path, { method, headers, credentials: "same-origin", body: payload }).catch(() => {
    throw new ApiError(0, NETWORK_CODE);
  });
}

async function ensureCsrf() {
  if (!readCookie(CSRF_COOKIE)) {
    await send("GET", CSRF_PATH);
  }
}

function refreshSession() {
  refreshing ??= ensureCsrf()
    .then(() => send("POST", REFRESH_PATH, {}))
    .then((response) => response.ok)
    .finally(() => {
      refreshing = null;
    });
  return refreshing;
}

async function fail(response) {
  const payload = await response.json().catch(() => ({}));
  throw new ApiError(response.status, payload.code ?? FALLBACK_CODE);
}

async function parse(response) {
  if (response.ok) {
    return response.status === 204 ? null : response.json();
  }
  return fail(response);
}

async function parseBlob(response) {
  return response.ok ? response.blob() : fail(response);
}

async function request(method, path, body, read = parse) {
  if (!SAFE_METHODS.has(method)) {
    await ensureCsrf();
  }
  let response = await send(method, path, body);
  if (response.status === 401 && !NO_REFRESH_PATHS.has(path)) {
    if (await refreshSession()) {
      response = await send(method, path, body);
    } else {
      setUser(null);
    }
  }
  const result = await read(response);
  if (response.ok && !SAFE_METHODS.has(method) && !path.startsWith(NOTIFICATIONS_PATH)) {
    writeListeners.forEach((listener) => listener());
  }
  return result;
}

const writeListeners = new Set();

export function onWrite(listener) {
  writeListeners.add(listener);
  return () => writeListeners.delete(listener);
}

export const api = {
  get: (path) => request("GET", path),
  blob: (path) => request("GET", path, undefined, parseBlob),
  post: (path, body) => request("POST", path, body),
  upload: (path, file) => request("POST", path, file),
  put: (path, body) => request("PUT", path, body),
  patch: (path, body) => request("PATCH", path, body),
  del: (path) => request("DELETE", path),
};
