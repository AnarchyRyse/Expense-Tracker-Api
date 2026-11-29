import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy import func

from .models import Expense

CATEGORY_RULES = {
    "travel": ["uber", "lyft", "delta", "airlines", "hotel", "airbnb"],
    "software": ["aws", "github", "slack", "notion", "figma", "openai", "anthropic"],
    "meals": ["restaurant", "cafe", "coffee", "doordash", "starbucks", "pizza"],
    "office": ["staples", "office depot", "paper"],
}


def categorize(vendor, description=""):
    """Rule-based categorization: first category with a matching keyword wins."""
    text = f"{vendor} {description}".lower()
    for category, keywords in CATEGORY_RULES.items():
        if any(keyword in text for keyword in keywords):
            return category
    return "uncategorized"


def to_cents(value):
    """Convert '1,250.50' or 12.5 to integer cents without float rounding errors."""
    try:
        dollars = Decimal(str(value).replace("$", "").replace(",", "").strip())
    except InvalidOperation:
        raise ValueError("amount must be a number")
    if dollars <= 0:
        raise ValueError("amount must be positive")
    return int((dollars * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_date(value):
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ValueError("date must be formatted YYYY-MM-DD")


def detect_flags(expense, large_threshold_cents):
    """Return a list of (code, message) pairs. The expense must already have an id."""
    flags = []
    same_vendor = Expense.query.filter(
        Expense.id != expense.id,
        func.lower(Expense.vendor) == expense.vendor.lower(),
    ).all()

    for other in same_vendor:
        if other.amount_cents == expense.amount_cents and other.spent_on == expense.spent_on:
            flags.append(("possible_duplicate", f"Same vendor, amount, and date as expense #{other.id}"))
            break

    if expense.amount_cents >= large_threshold_cents:
        flags.append(("large_amount", f"Amount is at or above the ${large_threshold_cents / 100:,.2f} review limit"))

    if len(same_vendor) >= 3:
        average = sum(e.amount_cents for e in same_vendor) / len(same_vendor)
        if expense.amount_cents > 3 * average:
            flags.append(("vendor_outlier", f"More than 3x this vendor's average of ${average / 100:,.2f}"))

    return flags


def extract_from_text(text):
    """Pull vendor, total, and date out of plain invoice text. Missing fields come back as None."""
    vendor = None
    match = re.search(r"^\s*(?:vendor|merchant|from)\s*:\s*(.+?)\s*$", text, re.IGNORECASE | re.MULTILINE)
    if match:
        vendor = match.group(1)

    amount = None
    # \b keeps "Subtotal" from matching; taking the last match prefers the final total.
    totals = re.findall(r"\b(?:total|amount due)\s*:?\s*\$?\s*([\d,]+(?:\.\d{1,2})?)", text, re.IGNORECASE)
    if totals:
        amount = totals[-1]

    spent_on = None
    match = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", text)
    if match:
        spent_on = match.group(1)

    return {"vendor": vendor, "amount": amount, "date": spent_on}
