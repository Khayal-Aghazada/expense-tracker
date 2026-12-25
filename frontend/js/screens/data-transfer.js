import { api } from "../api.js";
import { download } from "../core/download.js";
import { h } from "../core/escape.js";
import { t, tn } from "../core/i18n.js";
import { withBusy } from "../core/field.js";
import { openModal } from "../core/modal.js";
import { notifyError, notifySuccess } from "../core/notify.js";
import { card } from "../core/section.js";

const EXPORT_PATH = "/api/data/export";
const IMPORT_PATH = "/api/data/import";
const FORMATS = [
  { format: "csv", label: "CSV" },
  { format: "xlsx", label: "Excel" },
  { format: "pdf", label: "PDF" },
];

function count(label, value, tone) {
  return h("span", { class: `chip ${tone}` }, `${label} ${value}`);
}

function issueText(issue) {
  return t("import.line", { line: issue.line, reason: t(`import.issue.${issue.code}`, { cards: issue.detail ?? t("common.none") }) });
}

function previewFields(report) {
  return [
    { node: h("div", { class: "import-counts" }, count(t("import.new"), report.new, "is-upcoming"), count(t("import.duplicate"), report.duplicate, "is-paid"), count(t("import.invalid"), report.invalid, report.invalid > 0 ? "is-overdue" : "is-paid")) },
    { node: report.issues.length > 0 ? h("ul", { class: "import-issues" }, report.issues.map((issue) => h("li", {}, issueText(issue)))) : null },
    { node: report.invalid > 0 ? h("p", { class: "form-hint" }, t("import.invalid_notice")) : null },
  ];
}

function openPreview(file, report, onImported) {
  openModal({
    title: t("import.preview"),
    fields: previewFields(report),
    widgets: [],
    focus: document.body,
    validate: () => ({}),
    submit: async () => {
      if (report.invalid > 0) {
        throw new Error(t("import.invalid_notice"));
      }
      const result = await api.upload(IMPORT_PATH, file);
      notifySuccess(tn("import.imported", result.new));
      onImported();
    },
    submitLabel: t("common.confirm"),
  });
}

export function createTransfer(onImported) {
  const picker = h("input", { type: "file", accept: ".txt,text/plain", hidden: true });
  const importButton = h("button", { class: "btn", type: "button", onClick: () => picker.click() }, t("import.notepad"));

  picker.addEventListener("change", async () => {
    const [file] = picker.files;
    picker.value = "";
    if (!file) {
      return;
    }
    await withBusy(importButton, async () => {
      try {
        openPreview(file, await api.upload(`${IMPORT_PATH}/preview`, file), onImported);
      } catch (error) {
        notifyError(error);
      }
    });
  });

  const exports = FORMATS.map(({ format, label }) => h("button", { class: "btn btn-ghost", type: "button", onClick: () => download(`${EXPORT_PATH}?format=${format}`) }, label));

  return card(
    t("transfer.title"),
    h("div", { class: "transfer-row" }, h("span", { class: "field-label" }, t("transfer.import")), importButton, picker),
    h("div", { class: "transfer-row" }, h("span", { class: "field-label" }, t("transfer.export")), exports),
  );
}
