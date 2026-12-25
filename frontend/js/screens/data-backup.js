import { api } from "../api.js";
import { formatVienna } from "../core/datetime.js";
import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { card, loadInto } from "../core/section.js";

const STATUS_PATH = "/api/data/backup-status";

function buildStatus(status) {
  const text = status.last_backup_at ? t("backup.last", { time: formatVienna(status.last_backup_at) }) : t("backup.none");
  return h("p", { class: "muted" }, text);
}

export function createBackup() {
  const body = h("div", { class: "backup-body" });
  loadInto(body, () => api.get(STATUS_PATH), buildStatus);
  return card(t("backup.title"), body);
}
