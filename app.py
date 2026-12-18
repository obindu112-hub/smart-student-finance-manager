from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import os
import re
import secrets
import sqlite3
from functools import wraps
from pathlib import Path

import click
from flask import Flask, abort, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
DATABASE = Path(os.environ.get("FINANCE_DATABASE", BASE_DIR / "finance.db"))
CATEGORIES = {"Food", "Travel", "Education", "Shopping", "Other"}

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["JSON_SORT_KEYS"] = False


def get_db():
    if "db" not in g:
        DATABASE.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('candidate', 'admin')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id),
            type TEXT NOT NULL CHECK (type IN ('income', 'expense')),
            description TEXT NOT NULL,
            category TEXT NOT NULL,
            amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
            transaction_date TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS savings_goals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id),
            title TEXT NOT NULL,
            target_cents INTEGER NOT NULL CHECK (target_cents > 0),
            saved_cents INTEGER NOT NULL DEFAULT 0 CHECK (saved_cents >= 0),
            deadline TEXT
        );
        """
    )
    for table in ("transactions", "savings_goals"):
        columns = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
        if "user_id" not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER REFERENCES users(id)")

    budget_columns = {
        row["name"] for row in db.execute("PRAGMA table_info(budgets)")
    }
    if "budgets" not in {
        row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }:
        db.execute(
            """
            CREATE TABLE budgets (
                user_id INTEGER REFERENCES users(id),
                month TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0)
            )
            """
        )
    elif "user_id" not in budget_columns:
        db.execute("ALTER TABLE budgets RENAME TO budgets_legacy")
        db.execute(
            """
            CREATE TABLE budgets (
                user_id INTEGER REFERENCES users(id),
                month TEXT NOT NULL,
                amount_cents INTEGER NOT NULL CHECK (amount_cents > 0)
            )
            """
        )
        db.execute(
            """
            INSERT INTO budgets (user_id, month, amount_cents)
            SELECT NULL, month, amount_cents FROM budgets_legacy
            """
        )
        db.execute("DROP TABLE budgets_legacy")
    db.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS budgets_user_month_unique ON budgets(user_id, month)"
    )
    db.execute(
        """
        CREATE INDEX IF NOT EXISTS transactions_user_date
        ON transactions(user_id, transaction_date DESC, id DESC)
        """
    )
    db.commit()


@app.before_request
def load_current_user():
    if request.endpoint == "static":
        return
    init_db()
    user_id = session.get("user_id")
    g.current_user = None
    if user_id is not None:
        g.current_user = get_db().execute(
            "SELECT id, name, email, role FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if g.current_user is None:
            session.clear()


def candidate_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        user = getattr(g, "current_user", None)
        if user is None:
            return jsonify(error="Please sign in to continue."), 401
        if user["role"] != "candidate":
            return jsonify(error="Candidate access is required."), 403
        return view(*args, **kwargs)

    return wrapped


def valid_email(value):
    email = value.strip().lower() if isinstance(value, str) else ""
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError("Enter a valid email address.")
    return email


def validate_account(name, email, password):
    name = name.strip() if isinstance(name, str) else ""
    if not name or len(name) > 80:
        raise ValueError("Name must be between 1 and 80 characters.")
    email = valid_email(email)
    if not isinstance(password, str) or not 10 <= len(password) <= 128:
        raise ValueError("Password must be between 10 and 128 characters.")
    return name, email


def destination_for(user):
    return url_for("admin_dashboard" if user["role"] == "admin" else "index")


def create_admin_user(name, email, password):
    name, email = validate_account(name, email, password)
    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, 'admin')",
            (name, email, generate_password_hash(password)),
        )
        db.commit()
    except sqlite3.IntegrityError as error:
        db.rollback()
        raise ValueError("An account with that email already exists.") from error


@app.cli.command("create-admin")
def create_admin_command():
    """Create an administrator account using interactive prompts."""
    init_db()
    name = click.prompt("Admin name").strip()
    email = click.prompt("Admin email").strip()
    password = click.prompt("Password", hide_input=True, confirmation_prompt=True)
    try:
        create_admin_user(name, email, password)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    click.echo("Admin account created.")


def amount_to_cents(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid amount.")
    if not amount.is_finite() or amount <= 0:
        raise ValueError("Amount must be greater than zero.")
    if amount > Decimal("92233720368547758.07"):
        raise ValueError("Amount is too large.")
    try:
        cents = int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError("Enter an amount with at most two decimal places.")
    if cents == 0:
        raise ValueError("Amount must be at least one cent.")
    return cents


def nonnegative_amount_to_cents(value):
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Enter a valid amount.")
    if not amount.is_finite() or amount < 0:
        raise ValueError("Amount cannot be negative.")
    if amount > Decimal("92233720368547758.07"):
        raise ValueError("Amount is too large.")
    try:
        return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except InvalidOperation:
        raise ValueError("Enter an amount with at most two decimal places.")


def valid_month(value):
    try:
        parsed = date.fromisoformat(f"{value}-01")
    except (TypeError, ValueError):
        raise ValueError("Choose a valid month.")
    return parsed.strftime("%Y-%m")


def valid_date(value):
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise ValueError("Choose a valid date.")


def money(cents):
    return round(cents / 100, 2)


def request_object():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else None


def validated_transaction_data(data):
    transaction_type = data.get("type")
    description = data.get("description")
    description = description.strip() if isinstance(description, str) else ""
    category = data.get("category")
    amount_cents = amount_to_cents(data.get("amount"))
    transaction_date = valid_date(data.get("date"))
    if not isinstance(transaction_type, str) or transaction_type not in {"income", "expense"}:
        raise ValueError("Choose income or expense.")
    if not isinstance(category, str) or category not in CATEGORIES:
        raise ValueError("Choose a valid category.")
    if not description or len(description) > 80:
        raise ValueError("Description must be between 1 and 80 characters.")
    return transaction_type, description, category, amount_cents, transaction_date


def dashboard_data(user_id, month, transaction_type):
    db = get_db()
    totals = db.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN type = 'income' THEN amount_cents END), 0) AS income,
            COALESCE(SUM(CASE WHEN type = 'expense' THEN amount_cents END), 0) AS expenses
        FROM transactions
        WHERE user_id = ? AND substr(transaction_date, 1, 7) = ?
        """,
        (user_id, month),
    ).fetchone()
    budget = db.execute(
        "SELECT amount_cents FROM budgets WHERE user_id = ? AND month = ?",
        (user_id, month),
    ).fetchone()
    account_totals = db.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN type = 'income' THEN amount_cents END), 0) AS income,
            COALESCE(SUM(CASE WHEN type = 'expense' THEN amount_cents END), 0) AS expenses
        FROM transactions
        WHERE user_id = ?
        """,
        (user_id,),
    ).fetchone()
    recent = db.execute(
        """
        SELECT id, type, description, category, amount_cents, transaction_date
        FROM transactions
        WHERE user_id = ? AND (? = 'all' OR type = ?)
        ORDER BY transaction_date DESC, id DESC
        LIMIT 8
        """,
        (user_id, transaction_type, transaction_type),
    ).fetchall()
    categories = db.execute(
        """
        SELECT category, SUM(amount_cents) AS total
        FROM transactions
        WHERE user_id = ? AND type = 'expense' AND substr(transaction_date, 1, 7) = ?
        GROUP BY category
        ORDER BY total DESC
        """,
        (user_id, month),
    ).fetchall()
    months = []
    year, month_number = map(int, month.split("-"))
    for offset in range(5, -1, -1):
        index = year * 12 + month_number - 1 - offset
        chart_year, chart_month_index = divmod(index, 12)
        chart_month = f"{chart_year:04d}-{chart_month_index + 1:02d}"
        row = db.execute(
            """
            SELECT COALESCE(SUM(amount_cents), 0) AS total
            FROM transactions
            WHERE user_id = ? AND type = 'expense' AND substr(transaction_date, 1, 7) = ?
            """,
            (user_id, chart_month),
        ).fetchone()
        months.append({"month": chart_month, "amount": money(row["total"])})
    goals = db.execute(
        """
        SELECT id, title, target_cents, saved_cents, deadline
        FROM savings_goals WHERE user_id = ? ORDER BY id DESC
        """,
        (user_id,),
    ).fetchall()
    return {
        "month": month,
        "income": money(totals["income"]),
        "expenses": money(totals["expenses"]),
        "balance": money(account_totals["income"] - account_totals["expenses"]),
        "budget": money(budget["amount_cents"]) if budget else None,
        "budget_remaining": money(budget["amount_cents"] - totals["expenses"]) if budget else None,
        "recent_transactions": [
            {
                "id": row["id"],
                "type": row["type"],
                "description": row["description"],
                "category": row["category"],
                "amount": money(row["amount_cents"]),
                "date": row["transaction_date"],
            }
            for row in recent
        ],
        "category_spending": [
            {"category": row["category"], "amount": money(row["total"])}
            for row in categories
        ],
        "monthly_spending": months,
        "goals": [
            {
                "id": row["id"],
                "title": row["title"],
                "target": money(row["target_cents"]),
                "saved": money(row["saved_cents"]),
                "remaining": money(max(row["target_cents"] - row["saved_cents"], 0)),
                "deadline": row["deadline"],
            }
            for row in goals
        ],
    }


@app.get("/")
def index():
    user = getattr(g, "current_user", None)
    if user is None:
        return redirect(url_for("login"))
    if user["role"] == "admin":
        return redirect(url_for("admin_dashboard"))
    return render_template("index.html", current_user=user)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.current_user is not None:
        return redirect(destination_for(g.current_user))
    error = None
    if request.method == "POST":
        try:
            email = valid_email(request.form.get("email"))
        except ValueError:
            email = ""
        user = get_db().execute(
            "SELECT id, name, email, password_hash, role FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if user is None or not check_password_hash(
            user["password_hash"], request.form.get("password", "")
        ):
            error = "Email or password is incorrect."
        else:
            session.clear()
            session["user_id"] = user["id"]
            return redirect(destination_for(user))
    return render_template("auth.html", mode="login", error=error)


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.current_user is not None:
        return redirect(destination_for(g.current_user))
    error = None
    if request.method == "POST":
        try:
            name, email = validate_account(
                request.form.get("name"),
                request.form.get("email"),
                request.form.get("password"),
            )
            if request.form.get("password") != request.form.get("confirm_password"):
                raise ValueError("Passwords do not match.")
        except ValueError as validation_error:
            error = str(validation_error)
        else:
            db = get_db()
            try:
                db.execute("BEGIN IMMEDIATE")
                has_candidate = db.execute(
                    "SELECT 1 FROM users WHERE role = 'candidate' LIMIT 1"
                ).fetchone()
                cursor = db.execute(
                    """
                    INSERT INTO users (name, email, password_hash, role)
                    VALUES (?, ?, ?, 'candidate')
                    """,
                    (name, email, generate_password_hash(request.form["password"])),
                )
                user_id = cursor.lastrowid
                if has_candidate is None:
                    for table in ("transactions", "budgets", "savings_goals"):
                        db.execute(
                            f"UPDATE {table} SET user_id = ? WHERE user_id IS NULL",
                            (user_id,),
                        )
                db.commit()
            except sqlite3.IntegrityError:
                db.rollback()
                error = "An account with that email already exists."
            else:
                session.clear()
                session["user_id"] = user_id
                return redirect(url_for("index"))
    return render_template("auth.html", mode="register", error=error)


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/admin")
def admin_dashboard():
    user = getattr(g, "current_user", None)
    if user is None:
        return redirect(url_for("login"))
    if user["role"] != "admin":
        abort(403)
    candidates = get_db().execute(
        """
        SELECT name, email, created_at
        FROM users WHERE role = 'candidate'
        ORDER BY created_at DESC, id DESC
        """
    ).fetchall()
    return render_template(
        "admin.html", current_user=user, candidates=candidates
    )


@app.get("/api/dashboard")
@candidate_required
def get_dashboard():
    try:
        month = valid_month(request.args.get("month", date.today().strftime("%Y-%m")))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    transaction_type = request.args.get("type", "all")
    if transaction_type not in {"all", "income", "expense"}:
        return jsonify(error="Choose all, income, or expense transactions."), 400
    return jsonify(dashboard_data(g.current_user["id"], month, transaction_type))


@app.post("/api/transactions")
@candidate_required
def add_transaction():
    data = request_object()
    if data is None:
        return jsonify(error="Expected a JSON object."), 400
    try:
        (
            transaction_type,
            description,
            category,
            amount_cents,
            transaction_date,
        ) = validated_transaction_data(data)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    db = get_db()
    db.execute(
        """
        INSERT INTO transactions (user_id, type, description, category, amount_cents, transaction_date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            g.current_user["id"],
            transaction_type,
            description,
            category,
            amount_cents,
            transaction_date,
        ),
    )
    db.commit()
    return jsonify(message="Transaction added."), 201


@app.put("/api/transactions/<int:transaction_id>")
@candidate_required
def update_transaction(transaction_id):
    data = request_object()
    if data is None:
        return jsonify(error="Expected a JSON object."), 400
    try:
        (
            transaction_type,
            description,
            category,
            amount_cents,
            transaction_date,
        ) = validated_transaction_data(data)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    db = get_db()
    result = db.execute(
        """
        UPDATE transactions
        SET type = ?, description = ?, category = ?, amount_cents = ?, transaction_date = ?
        WHERE id = ? AND user_id = ?
        """,
        (
            transaction_type,
            description,
            category,
            amount_cents,
            transaction_date,
            transaction_id,
            g.current_user["id"],
        ),
    )
    if result.rowcount == 0:
        return jsonify(error="Transaction not found."), 404
    db.commit()
    return jsonify(message="Transaction updated."), 200


@app.delete("/api/transactions/<int:transaction_id>")
@candidate_required
def delete_transaction(transaction_id):
    db = get_db()
    result = db.execute(
        "DELETE FROM transactions WHERE id = ? AND user_id = ?",
        (transaction_id, g.current_user["id"]),
    )
    if result.rowcount == 0:
        return jsonify(error="Transaction not found."), 404
    db.commit()
    return jsonify(message="Transaction deleted."), 200


@app.delete("/api/transactions")
@candidate_required
def clear_transactions():
    db = get_db()
    result = db.execute(
        "DELETE FROM transactions WHERE user_id = ?",
        (g.current_user["id"],),
    )
    db.commit()
    return jsonify(message="All transactions cleared.", deleted=result.rowcount), 200


@app.post("/api/budget")
@candidate_required
def set_budget():
    data = request_object()
    if data is None:
        return jsonify(error="Expected a JSON object."), 400
    try:
        month = valid_month(data.get("month"))
        amount_cents = amount_to_cents(data.get("amount"))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    db = get_db()
    db.execute(
        """
        INSERT INTO budgets (user_id, month, amount_cents) VALUES (?, ?, ?)
        ON CONFLICT(user_id, month) DO UPDATE SET amount_cents = excluded.amount_cents
        """,
        (g.current_user["id"], month, amount_cents),
    )
    db.commit()
    return jsonify(message="Monthly budget saved."), 200


@app.post("/api/goals")
@candidate_required
def add_goal():
    data = request_object()
    if data is None:
        return jsonify(error="Expected a JSON object."), 400
    title = data.get("title")
    title = title.strip() if isinstance(title, str) else ""
    try:
        target_cents = amount_to_cents(data.get("target"))
        saved_cents = nonnegative_amount_to_cents(data.get("saved", "0"))
        deadline = valid_date(data["deadline"]) if data.get("deadline") else None
    except ValueError as error:
        return jsonify(error=str(error)), 400
    if not title or len(title) > 60:
        return jsonify(error="Goal name must be between 1 and 60 characters."), 400
    if saved_cents > target_cents:
        return jsonify(error="Saved amount cannot exceed the goal target."), 400
    db = get_db()
    db.execute(
        """
        INSERT INTO savings_goals (user_id, title, target_cents, saved_cents, deadline)
        VALUES (?, ?, ?, ?, ?)
        """,
        (g.current_user["id"], title, target_cents, saved_cents, deadline),
    )
    db.commit()
    return jsonify(message="Savings goal created."), 201


@app.put("/api/goals/<int:goal_id>")
@candidate_required
def update_goal(goal_id):
    data = request_object()
    if data is None:
        return jsonify(error="Expected a JSON object."), 400
    title = data.get("title")
    title = title.strip() if isinstance(title, str) else ""
    try:
        target_cents = amount_to_cents(data.get("target"))
        saved_cents = nonnegative_amount_to_cents(data.get("saved"))
        deadline = valid_date(data["deadline"]) if data.get("deadline") else None
    except ValueError as error:
        return jsonify(error=str(error)), 400
    if not title or len(title) > 60:
        return jsonify(error="Goal name must be between 1 and 60 characters."), 400
    if saved_cents > target_cents:
        return jsonify(error="Saved amount cannot exceed the goal target."), 400
    db = get_db()
    result = db.execute(
        """
        UPDATE savings_goals
        SET title = ?, target_cents = ?, saved_cents = ?, deadline = ?
        WHERE id = ? AND user_id = ?
        """,
        (title, target_cents, saved_cents, deadline, goal_id, g.current_user["id"]),
    )
    if result.rowcount == 0:
        return jsonify(error="Savings goal not found."), 404
    db.commit()
    return jsonify(message="Savings goal updated."), 200


@app.post("/api/goals/<int:goal_id>/contributions")
@candidate_required
def add_contribution(goal_id):
    data = request_object()
    if data is None:
        return jsonify(error="Expected a JSON object."), 400
    try:
        amount_cents = amount_to_cents(data.get("amount"))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    db = get_db()
    result = db.execute(
        """
        UPDATE savings_goals
        SET saved_cents = saved_cents + ?
        WHERE id = ? AND user_id = ? AND saved_cents + ? <= target_cents
        """,
        (amount_cents, goal_id, g.current_user["id"], amount_cents),
    )
    if result.rowcount == 0:
        goal_exists = db.execute(
            "SELECT 1 FROM savings_goals WHERE id = ? AND user_id = ?",
            (goal_id, g.current_user["id"]),
        ).fetchone()
        if goal_exists is None:
            return jsonify(error="Savings goal not found."), 404
        return jsonify(error="Contribution exceeds the remaining goal amount."), 400
    db.commit()
    return jsonify(message="Savings contribution added."), 200


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
