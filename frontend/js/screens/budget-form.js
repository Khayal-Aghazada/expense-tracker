import { TOTAL_CATEGORY, categoryLabel, categoryOptions } from "../core/categories.js";
import { h } from "../core/escape.js";
import { t } from "../core/i18n.js";
import { selectInput, textInput } from "../core/field.js";
import { CURRENCIES, toApiAmount } from "../core/format.js";
import { openModal } from "../core/modal.js";
import { segmented } from "../core/segmented.js";
import { createSelect } from "../core/select.js";
import { state } from "../core/state.js";
import { categoriesFor } from "../core/transactions.js";

const AMOUNT_PATTERN = /^\d{1,12}([.,]\d{1,2})?$/;
const EXPENSE = "EXPENSE";
const PERIODS = ["WEEKLY", "MONTHLY"];
const DEFAULT_PERIOD = "MONTHLY";

function initialValues(budget) {
  if (budget) {
    return { period: budget.period, category: budget.category, limit_amount: Number(budget.limit_amount).toFixed(2), currency: budget.currency };
  }
  return { period: DEFAULT_PERIOD, category: null, limit_amount: "", currency: state.user.preferred_currency };
}

function validate(values, available) {
  const errors = {};
  if (available.length === 0) {
    errors.category = t("budget.no_categories");
  } else if (!values.category) {
    errors.category = t("budget.error_category");
  }
  if (!AMOUNT_PATTERN.test(values.limit_amount.trim()) || Number(values.limit_amount.replace(",", ".")) <= 0) {
    errors.limit_amount = t("common.error_amount_positive");
  }
  return errors;
}

export function openBudgetForm({ budget, takenBudgets, onSubmit }) {
  const values = initialValues(budget);
  const availableFor = (period) =>
    budget ? [budget.category] : [TOTAL_CATEGORY, ...categoriesFor(EXPENSE)].filter((name) => !takenBudgets.some((taken) => taken.category === name && taken.period === period));
  let available = availableFor(values.period);
  const category = createSelect({
    items: categoryOptions(available),
    value: values.category,
    placeholder: t("transaction.error_category"),
    searchable: true,
    renderOption: ({ value }) => categoryLabel(value),
    onChange: (value) => {
      values.category = value;
    },
  });
  const period = segmented(
    PERIODS.map((value) => ({ value, text: t(`budget.period.${value}`) })),
    values.period,
    (value) => {
      values.period = value;
      available = availableFor(value);
      values.category = available.includes(values.category) ? values.category : null;
      category.setItems(categoryOptions(available), values.category);
    },
  );
  const limit = textInput(values, "limit_amount", { inputmode: "decimal", placeholder: "0.00" });

  openModal({
    title: budget ? t("budget.edit") : t("budget.add"),
    focus: limit,
    widgets: [category],
    validate: () => validate(values, available),
    submit: () => onSubmit({ period: values.period, category: values.category, limit_amount: toApiAmount(values.limit_amount.replace(",", ".")), currency: values.currency }),
    fields: [
      { name: "period", label: t("budget.period"), control: period.node },
      { name: "category", label: t("overview.category"), control: budget ? h("div", { class: "budget-locked" }, categoryLabel(budget.category)) : category.node },
      { name: "limit_amount", label: t("budget.limit"), control: limit },
      { name: "currency", label: t("common.currency"), control: selectInput(values, "currency", CURRENCIES) },
    ],
  });
}
