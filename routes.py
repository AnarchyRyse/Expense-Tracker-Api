from flask import Blueprint, current_app, jsonify, request
from sqlalchemy import func

from .models import AuditLog, Expense, Flag, db
from .services import categorize, detect_flags, extract_from_text, parse_date, to_cents

bp = Blueprint("api", __name__)


def _error(message, status=400, **extra):
    return jsonify({"error": message, **extra}), status


def _log(expense_id, action, detail=""):
    db.session.add(AuditLog(expense_id=expense_id, action=action, detail=detail))


def _save_expense(vendor, amount_cents, spent_on, description="", source="api"):
    expense = Expense(
        vendor=vendor.strip(),
        amount_cents=amount_cents,
        spent_on=spent_on,
        description=description,
        category=categorize(vendor, description),
    )
    db.session.add(expense)
    db.session.flush()  # assigns expense.id so flags and logs can reference it

    _log(expense.id, "created", f"source={source}")
    _log(expense.id, "categorized", f"category={expense.category}")

    flags = detect_flags(expense, current_app.config["LARGE_AMOUNT_CENTS"])
    for code, message in flags:
        db.session.add(Flag(expense_id=expense.id, code=code, message=message))
        _log(expense.id, "flagged", f"{code}: {message}")

    # Clean expenses are approved automatically; flagged ones wait for a person.
    if flags:
        expense.status = "pending_review"
        _log(expense.id, "sent_to_review", f"{len(flags)} flag(s)")
    else:
        expense.status = "approved"
        _log(expense.id, "auto_approved")

    db.session.commit()
    return expense


@bp.post("/expenses")
def create_expense():
    data = request.get_json(silent=True) or {}
    missing = [field for field in ("vendor", "amount", "date") if not data.get(field)]
    if missing:
        return _error(f"missing required fields: {', '.join(missing)}")
    try:
        cents = to_cents(data["amount"])
        spent_on = parse_date(data["date"])
    except ValueError as exc:
        return _error(str(exc))
    expense = _save_expense(data["vendor"], cents, spent_on, data.get("description", ""))
    return jsonify(expense.to_dict()), 201


@bp.post("/expenses/extract")
def extract_expense():
    """Create an expense from raw invoice text."""
    data = request.get_json(silent=True) or {}
    text = data.get("text", "")
    if not text.strip():
        return _error("text is required")
    found = extract_from_text(text)
    missing = [field for field, value in found.items() if not value]
    if missing:
        return _error("could not find: " + ", ".join(missing), status=422, extracted=found)
    try:
        cents = to_cents(found["amount"])
        spent_on = parse_date(found["date"])
    except ValueError as exc:
        return _error(str(exc), status=422, extracted=found)
    expense = _save_expense(found["vendor"], cents, spent_on, source="invoice_text")
    return jsonify(expense.to_dict()), 201


@bp.get("/expenses")
def list_expenses():
    query = Expense.query
    category = request.args.get("category")
    if category:
        query = query.filter(Expense.category == category)
    status = request.args.get("status")
    if status:
        query = query.filter(Expense.status == status)
    if request.args.get("flagged") == "true":
        query = query.filter(Expense.flags.any())
    expenses = query.order_by(Expense.spent_on.desc(), Expense.id.desc()).all()
    return jsonify([e.to_dict() for e in expenses])


@bp.get("/expenses/<int:expense_id>")
def get_expense(expense_id):
    return jsonify(db.get_or_404(Expense, expense_id).to_dict())


@bp.post("/expenses/<int:expense_id>/review")
def review_expense(expense_id):
    """A person approves or rejects an expense that was flagged."""
    expense = db.get_or_404(Expense, expense_id)
    data = request.get_json(silent=True) or {}

    decision = data.get("decision")
    if decision not in ("approve", "reject"):
        return _error("decision must be 'approve' or 'reject'")
    reviewer = (data.get("reviewer") or "").strip()
    if not reviewer:
        return _error("reviewer is required")
    if expense.status != "pending_review":
        return _error(f"expense is {expense.status}, only pending_review expenses can be reviewed", status=409)

    note = data.get("note", "")
    expense.status = "approved" if decision == "approve" else "rejected"
    expense.reviewed_by = reviewer
    expense.review_note = note
    _log(expense.id, expense.status, f"by {reviewer}" + (f": {note}" if note else ""))
    db.session.commit()
    return jsonify(expense.to_dict())


@bp.get("/expenses/<int:expense_id>/audit")
def get_audit_trail(expense_id):
    db.get_or_404(Expense, expense_id)
    entries = AuditLog.query.filter_by(expense_id=expense_id).order_by(AuditLog.id).all()
    return jsonify([entry.to_dict() for entry in entries])


@bp.get("/summary")
def summary():
    rows = (
        db.session.query(Expense.category, func.count(Expense.id), func.sum(Expense.amount_cents))
        .filter(Expense.status != "rejected")
        .group_by(Expense.category)
        .all()
    )
    flagged = Expense.query.filter(Expense.flags.any()).count()
    return jsonify(
        {
            "by_category": {
                category: {"count": count, "total": f"{(total or 0) / 100:.2f}"} for category, count, total in rows
            },
            "flagged_count": flagged,
            "pending_review_count": Expense.query.filter_by(status="pending_review").count(),
        }
    )
