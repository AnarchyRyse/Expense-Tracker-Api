from datetime import datetime, timezone

from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


def utcnow():
    return datetime.now(timezone.utc)


class Expense(db.Model):
    """One spend record. Money is stored as integer cents, never floats."""

    id = db.Column(db.Integer, primary_key=True)
    vendor = db.Column(db.String(120), nullable=False, index=True)
    amount_cents = db.Column(db.Integer, nullable=False)
    spent_on = db.Column(db.Date, nullable=False)
    description = db.Column(db.String(255), default="")
    category = db.Column(db.String(50), nullable=False)
    # approved | pending_review | rejected. Flagged expenses wait for a human decision.
    status = db.Column(db.String(20), nullable=False, default="approved", index=True)
    reviewed_by = db.Column(db.String(120))
    review_note = db.Column(db.String(255))
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)
    flags = db.relationship("Flag", backref="expense", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "vendor": self.vendor,
            "amount": f"{self.amount_cents / 100:.2f}",
            "amount_cents": self.amount_cents,
            "date": self.spent_on.isoformat(),
            "description": self.description,
            "category": self.category,
            "status": self.status,
            "reviewed_by": self.reviewed_by,
            "review_note": self.review_note,
            "flags": [{"code": f.code, "message": f.message} for f in self.flags],
        }


class Flag(db.Model):
    """A reason an expense looks risky. Flags never block an expense; they ask for review."""

    id = db.Column(db.Integer, primary_key=True)
    expense_id = db.Column(db.Integer, db.ForeignKey("expense.id"), nullable=False, index=True)
    code = db.Column(db.String(50), nullable=False)
    message = db.Column(db.String(255), nullable=False)


class AuditLog(db.Model):
    """Append-only record of what the system did and why."""

    id = db.Column(db.Integer, primary_key=True)
    expense_id = db.Column(db.Integer, nullable=False, index=True)
    action = db.Column(db.String(50), nullable=False)
    detail = db.Column(db.String(255), default="")
    created_at = db.Column(db.DateTime(timezone=True), default=utcnow)

    def to_dict(self):
        return {
            "action": self.action,
            "detail": self.detail,
            "at": self.created_at.isoformat() if self.created_at else None,
        }
