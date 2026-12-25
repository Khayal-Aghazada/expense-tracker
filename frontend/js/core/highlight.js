const POLL_MS = 100;
const GIVE_UP_MS = 3000;
const FLASH_MS = 2400;
const FLASH_CLASS = "is-flash";

function find(entity, block, waiting) {
  const row = document.querySelector(`[data-entity="${entity}"]`);
  return row ?? (waiting || !block ? null : document.querySelector(`[data-id="${block}"]`));
}

export function highlightEntity(entity, block) {
  const started = Date.now();
  const timer = setInterval(() => {
    const waiting = Date.now() - started < GIVE_UP_MS;
    const node = find(entity, block, waiting);
    if (node === null && waiting) {
      return;
    }
    clearInterval(timer);
    if (node !== null) {
      node.scrollIntoView({ block: "center", behavior: "smooth" });
      node.classList.add(FLASH_CLASS);
      setTimeout(() => node.classList.remove(FLASH_CLASS), FLASH_MS);
    }
  }, POLL_MS);
}
