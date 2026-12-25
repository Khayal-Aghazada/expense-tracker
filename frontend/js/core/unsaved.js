const checks = new Set();

export function trackUnsaved(isDirty) {
  checks.add(isDirty);
}

export function clearUnsaved() {
  checks.clear();
}

export function hasUnsaved() {
  return [...checks].some((isDirty) => isDirty());
}

window.addEventListener("beforeunload", (event) => {
  if (hasUnsaved()) {
    event.preventDefault();
    event.returnValue = "";
  }
});
