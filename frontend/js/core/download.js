import { h } from "./escape.js";

export function download(url) {
  const link = h("a", { href: url });
  document.body.append(link);
  link.click();
  link.remove();
}

export function saveBlob(blob, filename) {
  const url = URL.createObjectURL(blob);
  const link = h("a", { href: url, download: filename });
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
