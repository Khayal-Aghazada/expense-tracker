const LOGO_SVG =
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="40" height="40" aria-hidden="true">' +
  '<defs><linearGradient id="logo-gradient" x1="0" y1="0" x2="1" y2="1">' +
  '<stop offset="0" stop-color="#9cc4ff"/><stop offset="0.55" stop-color="#6ea8ff"/><stop offset="1" stop-color="#a78bfa"/>' +
  "</linearGradient></defs>" +
  '<rect width="40" height="40" rx="11" fill="url(#logo-gradient)"/>' +
  '<g fill="none" stroke="#0b1220" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">' +
  '<path d="M9 28 L16 20 L21 24 L30 12"/><path d="M23 12 H30 V19"/></g></svg>';

export function logoMark() {
  return document.importNode(new DOMParser().parseFromString(LOGO_SVG, "image/svg+xml").documentElement, true);
}

export function installFavicon() {
  document.querySelector('link[rel="icon"]').href = `data:image/svg+xml,${encodeURIComponent(LOGO_SVG)}`;
}
