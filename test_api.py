import pytest

from app import create_app


@pytest.fixture()
def client():
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:"})
    return app.test_client()


def post_expense(client, **overrides):
    payload = {"vendor": "Uber", "amount": "42.50", "date": "2026-11-02"}
    payload.update(overrides)
    return client.post("/expenses", json=payload)


def test_create_expense_is_categorized(client):
    response = post_expense(client)
    assert response.status_code == 201
    body = response.get_json()
    assert body["category"] == "travel"
    assert body["amount_cents"] == 4250
    assert body["flags"] == []


def test_money_is_exact_in_cents(client):
    assert post_expense(client, amount="0.10").get_json()["amount_cents"] == 10
    assert post_expense(client, amount="1,234.56", date="2026-11-03").get_json()["amount_cents"] == 123456


@pytest.mark.parametrize("amount", ["abc", "-5", "0"])
def test_rejects_bad_amounts(client, amount):
    assert post_expense(client, amount=amount).status_code == 400


def test_rejects_missing_fields_and_bad_dates(client):
    assert client.post("/expenses", json={"vendor": "Uber"}).status_code == 400
    assert post_expense(client, date="11/02/2026").status_code == 400


def test_duplicate_is_flagged(client):
    post_expense(client)
    second = post_expense(client).get_json()
    assert [f["code"] for f in second["flags"]] == ["possible_duplicate"]


def test_large_amount_is_flagged(client):
    body = post_expense(client, vendor="Delta Airlines", amount="2500").get_json()
    assert "large_amount" in [f["code"] for f in body["flags"]]


def test_vendor_outlier_is_flagged(client):
    for day in range(1, 5):
        post_expense(client, vendor="Starbucks", amount="10", date=f"2026-11-0{day}")
    body = post_expense(client, vendor="Starbucks", amount="80", date="2026-11-09").get_json()
    assert "vendor_outlier" in [f["code"] for f in body["flags"]]


def test_audit_trail_records_every_decision(client):
    expense_id = post_expense(client, amount="2500").get_json()["id"]
    trail = client.get(f"/expenses/{expense_id}/audit").get_json()
    assert [entry["action"] for entry in trail] == ["created", "categorized", "flagged", "sent_to_review"]


def test_extract_from_invoice_text(client):
    text = "Invoice\nVendor: GitHub\nDate: 2026-11-05\nSubtotal: $90.00\nTotal: $99.00\n"
    response = client.post("/expenses/extract", json={"text": text})
    assert response.status_code == 201
    body = response.get_json()
    assert body["vendor"] == "GitHub"
    assert body["amount_cents"] == 9900
    assert body["category"] == "software"


def test_extract_reports_missing_fields(client):
    response = client.post("/expenses/extract", json={"text": "Vendor: GitHub"})
    assert response.status_code == 422
    assert "amount" in response.get_json()["error"]


def test_filters_and_summary(client):
    post_expense(client)
    post_expense(client, vendor="GitHub", amount="20", date="2026-11-03")
    post_expense(client, vendor="GitHub", amount="3000", date="2026-11-04")
    assert len(client.get("/expenses?category=software").get_json()) == 2
    assert len(client.get("/expenses?flagged=true").get_json()) == 1
    summary = client.get("/summary").get_json()
    assert summary["by_category"]["software"]["count"] == 2
    assert summary["flagged_count"] == 1


def test_unknown_expense_returns_404(client):
    assert client.get("/expenses/999").status_code == 404


def test_clean_expense_is_auto_approved(client):
    body = post_expense(client).get_json()
    assert body["status"] == "approved"
    trail = client.get(f"/expenses/{body['id']}/audit").get_json()
    assert trail[-1]["action"] == "auto_approved"


def test_flagged_expense_waits_for_review(client):
    body = post_expense(client, amount="2500").get_json()
    assert body["status"] == "pending_review"
    pending = client.get("/expenses?status=pending_review").get_json()
    assert [e["id"] for e in pending] == [body["id"]]


def review(client, expense_id, **overrides):
    payload = {"decision": "approve", "reviewer": "dana", "note": "ok"}
    payload.update(overrides)
    return client.post(f"/expenses/{expense_id}/review", json=payload)


def test_reviewer_can_approve_and_it_is_logged(client):
    expense_id = post_expense(client, amount="2500").get_json()["id"]
    response = review(client, expense_id)
    assert response.status_code == 200
    body = response.get_json()
    assert body["status"] == "approved"
    assert body["reviewed_by"] == "dana"
    trail = client.get(f"/expenses/{expense_id}/audit").get_json()
    assert trail[-1] == {**trail[-1], "action": "approved", "detail": "by dana: ok"}


def test_reviewer_can_reject_and_rejected_spend_is_excluded_from_summary(client):
    expense_id = post_expense(client, vendor="Delta Airlines", amount="2500").get_json()["id"]
    assert review(client, expense_id, decision="reject").get_json()["status"] == "rejected"
    summary = client.get("/summary").get_json()
    assert "travel" not in summary["by_category"]
    assert summary["pending_review_count"] == 0


def test_only_pending_expenses_can_be_reviewed(client):
    clean_id = post_expense(client).get_json()["id"]
    assert review(client, clean_id).status_code == 409
    flagged_id = post_expense(client, amount="2500", date="2026-11-09").get_json()["id"]
    assert review(client, flagged_id).status_code == 200
    assert review(client, flagged_id).status_code == 409  # cannot review twice


def test_review_validates_input(client):
    expense_id = post_expense(client, amount="2500").get_json()["id"]
    assert review(client, expense_id, decision="maybe").status_code == 400
    assert review(client, expense_id, reviewer="").status_code == 400
    assert review(client, 999).status_code == 404
