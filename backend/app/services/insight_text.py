from decimal import Decimal

from app.schemas.insight import InsightOut

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONEY_KEYS = ("amount", "average", "projected", "net", "income", "current", "previous")
TEMPLATES = {
    "biggest_expense": "Biggest expense: {amount} on {category} ({date}).",
    "top_category": "Top category: {category} with {amount} ({percent} of spending).",
    "category_increase": "{category} is up {percent} ({amount} more than the previous period).",
    "category_decrease": "{category} is down {percent} ({amount} less than the previous period).",
    "total_up": "Spending is up {percent} ({amount} more) compared with the previous period.",
    "total_down": "Spending is down {percent} ({amount} less) compared with the previous period.",
    "savings_rate": "You kept {percent} of your income ({net} of {income}).",
    "daily_average": "You spend {average} per day; projected month-end spending is {projected}.",
    "busiest_weekday": "Busiest weekday: {weekday} ({amount} spent).",
    "no_spend_days": "{count} of {days} days had no spending.",
}


def _format(key: str, value: Decimal | int | str, currency: str) -> str:
    if key in MONEY_KEYS:
        return f"{value} {currency}"
    if key == "percent":
        return f"{value}%"
    if key == "weekday":
        return WEEKDAYS[int(value)]
    return str(value)


def describe(insight: InsightOut, currency: str) -> str:
    return TEMPLATES[insight.code].format(**{key: _format(key, value, currency) for key, value in insight.params.items()})
