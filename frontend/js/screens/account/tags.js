import { api } from "../../api.js";
import { confirmDialog } from "../../core/dialog.js";
import { h } from "../../core/escape.js";
import { textInput } from "../../core/field.js";
import { t } from "../../core/i18n.js";
import { iconButton } from "../../core/icon-button.js";
import { openModal } from "../../core/modal.js";
import { notifyError, notifySuccess } from "../../core/notify.js";
import { card } from "../../core/section.js";
import { createSelect } from "../../core/select.js";
import { MAX_TAG_LENGTH } from "../../core/tag-input.js";

const TAGS_PATH = "/api/tags";
const NAME_PATTERN = /^[\p{L}\p{N}\p{M}_ -]+$/u;

export function render() {
  const list = h("ul", { class: "tag-manager" });
  const empty = h("p", { class: "bill-empty" }, t("tags.none"));
  let tags = [];

  function draw() {
    list.replaceChildren(...tags.map(row));
    empty.hidden = tags.length > 0;
  }

  function row(tag) {
    const actions = h(
      "div",
      { class: "row-actions" },
      iconButton("edit", t("tags.rename"), () => openRename(tag)),
      iconButton("swap", t("tags.merge"), () => openMerge(tag)),
      iconButton("trash", t("common.delete"), () => onDelete(tag), "is-danger"),
    );
    return h("li", { class: "tag-manager-row" }, h("span", { class: "tag-chip" }, tag.name), h("span", { class: "tag-count", title: t("tags.usage", { count: tag.usage_count }) }, String(tag.usage_count)), actions);
  }

  async function refresh() {
    try {
      tags = await api.get(TAGS_PATH);
      draw();
    } catch (error) {
      notifyError(error);
    }
  }

  function openRename(tag) {
    const values = { name: tag.name };
    const input = textInput(values, "name", { maxlength: MAX_TAG_LENGTH });
    openModal({
      title: t("tags.rename"),
      focus: input,
      validate: () => (NAME_PATTERN.test(values.name.trim()) ? {} : { name: t("tags.error_invalid") }),
      submit: async () => {
        await api.patch(`${TAGS_PATH}/${tag.id}`, { name: values.name.trim() });
        notifySuccess(t("tags.renamed"));
        await refresh();
      },
      fields: [{ name: "name", label: t("tags.name"), control: input }],
    });
  }

  function openMerge(tag) {
    const others = tags.filter((item) => item.id !== tag.id);
    const values = { target_id: null };
    const target = createSelect({
      items: others.map((item) => ({ value: item.id, text: item.name })),
      placeholder: t("tags.merge_target"),
      searchable: true,
      onChange: (value) => {
        values.target_id = value;
      },
    });
    openModal({
      title: t("tags.merge_title", { name: tag.name }),
      focus: target.node.querySelector("button"),
      widgets: [target],
      submitLabel: t("tags.merge"),
      validate: () => (values.target_id === null ? { target_id: t("tags.error_target") } : {}),
      submit: async () => {
        await api.post(`${TAGS_PATH}/${tag.id}/merge`, { target_id: values.target_id });
        notifySuccess(t("tags.merged"));
        await refresh();
      },
      fields: [{ name: "target_id", label: t("tags.merge_into"), control: target.node }],
    });
  }

  async function onDelete(tag) {
    if (!(await confirmDialog(t("tags.confirm_delete", { name: tag.name }), t("tags.delete")))) {
      return;
    }
    try {
      await api.del(`${TAGS_PATH}/${tag.id}`);
      notifySuccess(t("tags.deleted"));
      await refresh();
    } catch (error) {
      notifyError(error);
    }
  }

  refresh();
  return card(t("tags.title"), h("p", { class: "muted" }, t("tags.hint")), list, empty);
}
