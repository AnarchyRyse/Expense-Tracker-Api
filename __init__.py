import os

from flask import Flask

from .models import db


def create_app(config=None):
    app = Flask(__name__)
    # SQLite by default so it runs anywhere; set DATABASE_URL for PostgreSQL, e.g.
    # postgresql+psycopg2://user:password@localhost:5432/expenses
    app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get("DATABASE_URL", "sqlite:///expenses.db")
    app.config["LARGE_AMOUNT_CENTS"] = 100_000  # flag anything at or above $1,000.00
    if config:
        app.config.update(config)

    db.init_app(app)

    from .routes import bp

    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()

    return app
