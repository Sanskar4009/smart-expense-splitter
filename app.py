from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from io import BytesIO
from typing import Any, Dict, Iterable, List, Optional, Tuple

import sqlite3
from flask import (
    Flask,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    flash,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from functools import wraps

from algorithm import DebtEdge, format_transfers, minimize_cash_flow


try:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas
except Exception:  # pragma: no cover
    # reportlab will be installed in the container image via requirements.txt
    letter = None
    canvas = None


APP_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(APP_DIR, "database", "expense.db")


def create_app() -> Flask:
    app = Flask(__name__, template_folder="templates", static_folder="static")

    app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    # Reload templates on change (helps during development without full debug mode).
    app.config["TEMPLATES_AUTO_RELOAD"] = True

    init_db()

    register_routes(app)
    return app


def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = db_connect()
    cur = conn.cursor()

    # users
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            display_name TEXT NOT NULL,
            theme_preference TEXT NOT NULL DEFAULT 'light',
            notifications_enabled INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # members
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_members_user_id ON members(user_id);")

    # expenses
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            total_amount REAL NOT NULL,
            payer_member_id INTEGER NOT NULL,
            split_type TEXT NOT NULL, -- equal | custom
            shares_json TEXT NOT NULL, -- JSON mapping member_id -> share amount
            notes TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_expenses_user_id ON expenses(user_id);")

    # transactions
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            from_member_id INTEGER NOT NULL,
            to_member_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            expense_id INTEGER,
            tx_type TEXT NOT NULL DEFAULT 'debt', -- debt | optimized
            batch_id TEXT,
            is_active INTEGER NOT NULL DEFAULT 1, -- 1 open, 0 settled
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            notes TEXT,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """
    )
    cur.execute("CREATE INDEX IF NOT EXISTS idx_tx_user_id ON transactions(user_id);")
    cur.execute(
        "CREATE INDEX IF NOT EXISTS idx_tx_active_debts ON transactions(user_id, tx_type, is_active);"
    )

    conn.commit()
    conn.close()


def current_user_id() -> Optional[int]:
    uid = session.get("user_id")
    if isinstance(uid, int):
        return uid
    return None


def login_required(view_func):
    @wraps(view_func)
    def wrapper(*args, **kwargs):
        if not current_user_id():
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)

    return wrapper


def get_user_theme(user_id: int) -> str:
    conn = db_connect()
    row = conn.execute("SELECT theme_preference FROM users WHERE id=?", (user_id,)).fetchone()
    conn.close()
    return (row["theme_preference"] if row else "light") or "light"


def get_members(user_id: int) -> List[sqlite3.Row]:
    conn = db_connect()
    rows = conn.execute(
        "SELECT id, name FROM members WHERE user_id=? ORDER BY name ASC", (user_id,)
    ).fetchall()
    conn.close()
    return list(rows)


def get_member_map(user_id: int) -> Dict[int, str]:
    return {m["id"]: m["name"] for m in get_members(user_id)}


def parse_float(val: Any) -> Optional[float]:
    try:
        if val is None:
            return None
        s = str(val).strip()
        if s == "":
            return None
        return float(s)
    except Exception:
        return None


def parse_json_dict(val: str) -> Dict[str, float]:
    if not val:
        return {}
    data = json.loads(val)
    # Ensure all values are floats
    return {str(k): float(v) for k, v in data.items()}


def safe_round_money(x: float) -> float:
    # Use 2 decimals as typical currency rounding.
    return round(float(x) + 1e-12, 2)


def compute_equal_shares(total_amount: float, member_ids: List[int]) -> Dict[str, float]:
    n = len(member_ids)
    if n <= 0:
        return {}

    base = safe_round_money(total_amount / n)
    shares = {str(mid): base for mid in member_ids}

    # Distribute remainder (due to rounding) to the first member for deterministic results.
    assigned = base * n
    remainder = safe_round_money(total_amount - assigned)
    if abs(remainder) >= 0.01:
        first_id = member_ids[0]
        shares[str(first_id)] = safe_round_money(shares[str(first_id)] + remainder)

    # Final safety clamp
    # NOTE: Floating money is tricky; we tolerate tiny drift elsewhere during validation.
    return {k: safe_round_money(v) for k, v in shares.items()}


def rebuild_transactions_for_user(user_id: int) -> None:
    """
    Rebuild transactions for the user from current expenses.

    We intentionally regenerate only `tx_type='debt'` rows because:
    - `tx_type='optimized'` rows are derived from past debt edges and do not
      keep a reliable `expense_id` link.

    So after any expense deletion, we wipe transactions then recreate debts
    from `expenses.shares_json`.
    """

    conn = db_connect()

    # Remove all transactions; we'll recreate debts for consistency.
    conn.execute("DELETE FROM transactions WHERE user_id=?", (user_id,))

    members = get_members(user_id)
    member_ids = {int(m["id"]) for m in members}

    expenses = conn.execute(
        """
        SELECT id, payer_member_id, shares_json
        FROM expenses
        WHERE user_id=?
        ORDER BY created_at DESC
        """,
        (user_id,),
    ).fetchall()

    for e in expenses:
        expense_id = int(e["id"])
        payer_member_id = int(e["payer_member_id"])
        shares = parse_json_dict(e["shares_json"])  # member_id(str)->amount

        for mid_str, amount in shares.items():
            try:
                mid = int(mid_str)
            except Exception:
                continue

            if mid == payer_member_id:
                continue
            if mid not in member_ids:
                # Member removed after expense: skip to avoid invalid edges.
                continue

            owe_amount = safe_round_money(float(amount))
            if owe_amount <= 0:
                continue

            conn.execute(
                """
                INSERT INTO transactions
                (user_id, from_member_id, to_member_id, amount, expense_id, tx_type, batch_id, is_active, notes)
                VALUES (?, ?, ?, ?, ?, 'debt', NULL, 1, NULL)
                """,
                (user_id, mid, payer_member_id, owe_amount, expense_id),
            )

    conn.commit()
    conn.close()


def set_user_session(user_id: int) -> None:
    session["user_id"] = int(user_id)


def register_routes(app: Flask) -> None:
    @app.get("/")
    def splash() -> Any:
        # Splash screen shown for both logged-in and logged-out; JS redirects.
        return render_template("index.html")

    @app.get("/api/session")
    def api_session():
        uid = current_user_id()
        if not uid:
            return jsonify({"loggedIn": False})
        conn = db_connect()
        row = conn.execute("SELECT id, display_name FROM users WHERE id=?", (uid,)).fetchone()
        conn.close()
        return jsonify({"loggedIn": True, "user": {"id": uid, "display_name": row["display_name"]}})

    @app.get("/login")
    def login():
        if current_user_id():
            return redirect(url_for("dashboard"))
        return render_template("login.html")

    @app.post("/login")
    def login_post():
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter your email and password.", "error")
            return redirect(url_for("login"))

        conn = db_connect()
        user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        conn.close()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
            return redirect(url_for("login"))

        set_user_session(int(user["id"]))
        return redirect(url_for("dashboard"))

    @app.get("/signup")
    def signup():
        if current_user_id():
            return redirect(url_for("dashboard"))
        return render_template("signup.html")

    @app.post("/signup")
    def signup_post():
        email = request.form.get("email", "").strip().lower()
        display_name = request.form.get("display_name", "").strip()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not email or not display_name or not password or not confirm:
            flash("All fields are required.", "error")
            return redirect(url_for("signup"))
        if "@" not in email or "." not in email:
            flash("Please enter a valid email.", "error")
            return redirect(url_for("signup"))
        if len(password) < 6:
            flash("Password must be at least 6 characters.", "error")
            return redirect(url_for("signup"))
        if password != confirm:
            flash("Passwords do not match.", "error")
            return redirect(url_for("signup"))

        conn = db_connect()
        existing = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
        if existing:
            conn.close()
            flash("Email already registered. Please log in.", "error")
            return redirect(url_for("login"))

        password_hash = generate_password_hash(password)
        conn.execute(
            "INSERT INTO users (email, password_hash, display_name) VALUES (?, ?, ?)",
            (email, password_hash, display_name),
        )
        user_id = conn.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()["id"]
        conn.commit()
        conn.close()

        set_user_session(int(user_id))
        flash("Account created successfully.", "success")
        return redirect(url_for("dashboard"))

    @app.get("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)

        conn = db_connect()
        total_expenses = conn.execute(
            "SELECT COALESCE(SUM(total_amount), 0) AS s FROM expenses WHERE user_id=?",
            (user_id,),
        ).fetchone()["s"]
        total_members = conn.execute(
            "SELECT COUNT(*) AS c FROM members WHERE user_id=?", (user_id,)
        ).fetchone()["c"]

        # Pending balances come only from open debt transactions.
        active_debts = conn.execute(
            """
            SELECT from_member_id, to_member_id, amount
            FROM transactions
            WHERE user_id=? AND tx_type='debt' AND is_active=1
            """,
            (user_id,),
        ).fetchall()
        member_ids = [m["id"] for m in get_members(user_id)]

        # Compute pending with plain Python (small datasets).
        pending: Dict[int, float] = {mid: 0.0 for mid in member_ids}
        for row in active_debts:
            pending[row["from_member_id"]] = pending.get(row["from_member_id"], 0.0) - float(
                row["amount"]
            )
            pending[row["to_member_id"]] = pending.get(row["to_member_id"], 0.0) + float(
                row["amount"]
            )
        pending_sorted = [
            {"member_id": mid, "name": name, "balance": safe_round_money(bal)}
            for mid, bal in pending.items()
            for name in [get_member_map(user_id).get(mid, "Unknown")]
        ]
        pending_sorted = [p for p in pending_sorted if abs(p["balance"]) >= 0.009]

        recent_transactions = conn.execute(
            """
            SELECT t.id, t.amount, t.tx_type, t.created_at,
                   fm.name AS from_name, tm.name AS to_name
            FROM transactions t
            JOIN members fm ON fm.id = t.from_member_id
            JOIN members tm ON tm.id = t.to_member_id
            WHERE t.user_id=?
            ORDER BY t.created_at DESC
            LIMIT 8
            """,
            (user_id,),
        ).fetchall()
        conn.close()

        return render_template(
            "dashboard.html",
            theme=theme,
            total_expenses=safe_round_money(total_expenses),
            total_members=int(total_members),
            pending_balances=pending_sorted,
            recent_transactions=recent_transactions,
        )

    @app.get("/members")
    @login_required
    def members_page():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)
        members = get_members(user_id)
        return render_template("members.html", theme=theme, members=members)

    @app.post("/members/add")
    @login_required
    def members_add():
        user_id = current_user_id()
        assert user_id is not None

        name = request.form.get("name", "").strip()
        if not name or len(name) < 2:
            flash("Member name must be at least 2 characters.", "error")
            return redirect(url_for("members_page"))

        conn = db_connect()
        conn.execute("INSERT INTO members (user_id, name) VALUES (?, ?)", (user_id, name))
        conn.commit()
        conn.close()

        flash("Member added.", "success")
        return redirect(url_for("members_page"))

    @app.post("/members/remove")
    @login_required
    def members_remove():
        user_id = current_user_id()
        assert user_id is not None
        member_id = request.form.get("member_id", "")
        try:
            member_id_int = int(member_id)
        except Exception:
            flash("Invalid member.", "error")
            return redirect(url_for("members_page"))

        conn = db_connect()
        usage = conn.execute(
            """
            SELECT COUNT(*) AS c
            FROM transactions
            WHERE user_id=? AND (from_member_id=? OR to_member_id=?)
            """,
            (user_id, member_id_int, member_id_int),
        ).fetchone()["c"]

        payer_usage = conn.execute(
            "SELECT COUNT(*) AS c FROM expenses WHERE user_id=? AND payer_member_id=?",
            (user_id, member_id_int),
        ).fetchone()["c"]

        if usage > 0 or payer_usage > 0:
            conn.close()
            flash("Cannot remove member with existing transactions/expenses.", "error")
            return redirect(url_for("members_page"))

        conn.execute("DELETE FROM members WHERE user_id=? AND id=?", (user_id, member_id_int))
        conn.commit()
        conn.close()

        flash("Member removed.", "success")
        return redirect(url_for("members_page"))

    @app.get("/expenses")
    @login_required
    def expenses_page():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)

        conn = db_connect()
        members = get_members(user_id)
        expenses = conn.execute(
            """
            SELECT e.*, 
                   m.name AS payer_name
            FROM expenses e
            JOIN members m ON m.id = e.payer_member_id
            WHERE e.user_id=?
            ORDER BY e.created_at DESC
            LIMIT 8
            """,
            (user_id,),
        ).fetchall()
        conn.close()
        return render_template("expenses.html", theme=theme, members=members, expenses=expenses)

    @app.post("/expenses/add")
    @login_required
    def expenses_add():
        user_id = current_user_id()
        assert user_id is not None

        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        total_amount = parse_float(request.form.get("total_amount"))
        payer_member_id_raw = request.form.get("payer_member_id")
        notes = request.form.get("notes", "").strip()
        split_type = request.form.get("split_type", "equal")

        if not title or len(title) < 2:
            flash("Please enter a valid expense title.", "error")
            return redirect(url_for("expenses_page"))
        if not category:
            flash("Please select a category.", "error")
            return redirect(url_for("expenses_page"))
        if total_amount is None or total_amount <= 0:
            flash("Total amount must be greater than 0.", "error")
            return redirect(url_for("expenses_page"))
        try:
            payer_member_id = int(payer_member_id_raw)
        except Exception:
            flash("Please select a valid payer.", "error")
            return redirect(url_for("expenses_page"))

        members = get_members(user_id)
        if len(members) < 2:
            flash("Add at least 2 members first.", "error")
            return redirect(url_for("members_page"))

        member_ids = [m["id"] for m in members]
        if payer_member_id not in member_ids:
            flash("Invalid payer member.", "error")
            return redirect(url_for("expenses_page"))

        shares: Dict[str, float] = {}
        if split_type == "equal":
            shares = compute_equal_shares(float(total_amount), member_ids)
        else:
            # Custom: expect share_<memberId> fields.
            shares = {}
            for mid in member_ids:
                raw = request.form.get(f"share_{mid}")
                v = parse_float(raw)
                if v is None or v < 0:
                    flash("Enter valid custom shares for all members.", "error")
                    return redirect(url_for("expenses_page"))
                shares[str(mid)] = safe_round_money(v)

            sum_shares = safe_round_money(sum(shares.values()))
            # Allow small floating drift
            if abs(sum_shares - safe_round_money(total_amount)) > 0.05:
                flash("Custom shares must add up to total amount.", "error")
                return redirect(url_for("expenses_page"))

        conn = db_connect()
        cur = conn.cursor()
        cur.execute(
            """
            INSERT INTO expenses
            (user_id, title, category, total_amount, payer_member_id, split_type, shares_json, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                title,
                category,
                safe_round_money(total_amount),
                payer_member_id,
                split_type,
                json.dumps(shares),
                notes,
            ),
        )
        expense_id = cur.lastrowid

        # Create debt transactions: every non-payer owes their share to the payer.
        for mid in member_ids:
            if mid == payer_member_id:
                continue
            owe_amount = safe_round_money(shares.get(str(mid), 0.0))
            if owe_amount <= 0:
                continue
            cur.execute(
                """
                INSERT INTO transactions
                (user_id, from_member_id, to_member_id, amount, expense_id, tx_type, batch_id, is_active, notes)
                VALUES (?, ?, ?, ?, ?, 'debt', NULL, 1, NULL)
                """,
                (user_id, mid, payer_member_id, owe_amount, expense_id),
            )

        conn.commit()
        conn.close()

        flash("Expense added and balances updated.", "success")
        return redirect(url_for("expenses_page"))

    @app.post("/expenses/remove/<int:expense_id>")
    @login_required
    def expenses_remove(expense_id: int):
        user_id = current_user_id()
        assert user_id is not None

        conn = db_connect()
        expense = conn.execute(
            "SELECT id FROM expenses WHERE user_id=? AND id=?",
            (user_id, expense_id),
        ).fetchone()
        if not expense:
            conn.close()
            flash("Expense not found.", "error")
            return redirect(url_for("expenses_page"))

        # Delete expense and rebuild all derived debts to keep history consistent.
        conn.execute("DELETE FROM expenses WHERE user_id=? AND id=?", (user_id, expense_id))
        conn.commit()
        conn.close()

        rebuild_transactions_for_user(user_id)

        flash("Expense removed and balances rebuilt.", "success")
        return redirect(url_for("expenses_page"))

    @app.get("/transactions")
    @login_required
    def transactions_page():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)

        q = request.args.get("q", "").strip()
        tx_type = request.args.get("tx_type", "all")
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()

        conn = db_connect()
        where = ["t.user_id=?"]
        params: List[Any] = [user_id]

        if tx_type != "all":
            where.append("t.tx_type=?")
            params.append(tx_type)

        if q:
            where.append("(fm.name LIKE ? OR tm.name LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like])

        if date_from:
            where.append("date(t.created_at) >= date(?)")
            params.append(date_from)
        if date_to:
            where.append("date(t.created_at) <= date(?)")
            params.append(date_to)

        where_sql = " AND ".join(where)
        rows = conn.execute(
            f"""
            SELECT t.id, t.amount, t.tx_type, t.is_active, t.created_at,
                   fm.name AS from_name, tm.name AS to_name,
                   e.title AS expense_title
            FROM transactions t
            JOIN members fm ON fm.id=t.from_member_id
            JOIN members tm ON tm.id=t.to_member_id
            LEFT JOIN expenses e ON e.id=t.expense_id
            WHERE {where_sql}
            ORDER BY t.created_at DESC
            LIMIT 200
            """,
            tuple(params),
        ).fetchall()
        conn.close()

        return render_template(
            "transactions.html",
            theme=theme,
            transactions=rows,
            query=q,
            tx_type=tx_type,
            date_from=date_from,
            date_to=date_to,
        )

    @app.get("/transactions/export-pdf")
    @login_required
    def export_transactions_pdf():
        user_id = current_user_id()
        assert user_id is not None

        q = request.args.get("q", "").strip()
        tx_type = request.args.get("tx_type", "all")
        date_from = request.args.get("date_from", "").strip()
        date_to = request.args.get("date_to", "").strip()

        if canvas is None:
            # Avoid a raw 500 for a better UI/UX. This can happen if reportlab
            # is not installed in the current runtime environment.
            flash(
                "PDF export is not available right now. Please install `reportlab` and restart the server.",
                "error",
            )
            return redirect(
                url_for(
                    "transactions_page",
                    q=q,
                    tx_type=tx_type,
                    date_from=date_from,
                    date_to=date_to,
                )
            )

        conn = db_connect()
        where = ["t.user_id=?"]
        params: List[Any] = [user_id]
        if tx_type != "all":
            where.append("t.tx_type=?")
            params.append(tx_type)
        if q:
            where.append("(fm.name LIKE ? OR tm.name LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like])
        if date_from:
            where.append("date(t.created_at) >= date(?)")
            params.append(date_from)
        if date_to:
            where.append("date(t.created_at) <= date(?)")
            params.append(date_to)

        where_sql = " AND ".join(where)
        rows = conn.execute(
            f"""
            SELECT t.amount, t.tx_type, t.is_active, t.created_at,
                   fm.name AS from_name, tm.name AS to_name,
                   e.title AS expense_title
            FROM transactions t
            JOIN members fm ON fm.id=t.from_member_id
            JOIN members tm ON tm.id=t.to_member_id
            LEFT JOIN expenses e ON e.id=t.expense_id
            WHERE {where_sql}
            ORDER BY t.created_at DESC
            """,
            tuple(params),
        ).fetchall()

        user = conn.execute("SELECT display_name FROM users WHERE id=?", (user_id,)).fetchone()
        conn.close()

        # Create PDF.
        buffer = BytesIO()
        c = canvas.Canvas(buffer, pagesize=letter)
        width, height = letter
        y = height - 60

        title = "Smart Expense Splitter - Transactions"
        c.setFont("Helvetica-Bold", 16)
        c.drawString(54, y, title)
        y -= 24
        c.setFont("Helvetica", 10)
        subtitle = f"User: {user['display_name']}  |  Exported: {datetime.now().strftime('%Y-%m-%d %H:%M')}"
        c.drawString(54, y, subtitle)
        y -= 18

        filters = []
        if q:
            filters.append(f"q='{q}'")
        if tx_type != "all":
            filters.append(f"tx_type='{tx_type}'")
        if date_from:
            filters.append(f"from={date_from}")
        if date_to:
            filters.append(f"to={date_to}")
        if filters:
            c.drawString(54, y, "Filters: " + ", ".join(filters))
            y -= 18

        c.setFont("Helvetica-Bold", 10)
        c.drawString(54, y, "Date")
        c.drawString(180, y, "From")
        c.drawString(320, y, "To")
        c.drawString(450, y, "Type")
        c.drawString(520, y, "Amount")
        y -= 10
        c.line(54, y, 570, y)
        y -= 14

        def new_page_if_needed(lines_needed: int = 1):
            nonlocal y
            if y < 60 + lines_needed * 12:
                c.showPage()
                y = height - 60

        c.setFont("Helvetica", 9)
        for r in rows[:1000]:
            new_page_if_needed(1)
            dt = r["created_at"][:19].replace("T", " ")
            c.drawString(54, y, dt)
            c.drawString(180, y, str(r["from_name"])[:18])
            c.drawString(320, y, str(r["to_name"])[:18])
            c.drawString(450, y, str(r["tx_type"]))
            c.drawString(520, y, f"₹ {float(r['amount']):.2f}")
            y -= 14

        c.save()
        buffer.seek(0)
        filename = f"transactions_{datetime.now().strftime('%Y%m%d_%H%M%S')}.pdf"
        return send_file(
            buffer,
            mimetype="application/pdf",
            as_attachment=True,
            download_name=filename,
        )

    @app.get("/analytics")
    @login_required
    def analytics_page():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)

        conn = db_connect()
        # Category totals
        cat_rows = conn.execute(
            """
            SELECT category, COALESCE(SUM(total_amount),0) AS total
            FROM expenses
            WHERE user_id=?
            GROUP BY category
            ORDER BY total DESC
            """,
            (user_id,),
        ).fetchall()
        categories = [r["category"] for r in cat_rows]
        category_totals = [safe_round_money(r["total"]) for r in cat_rows]

        # Monthly trends (last 6 months)
        trend_rows = conn.execute(
            """
            SELECT strftime('%Y-%m', created_at) AS month, COALESCE(SUM(total_amount),0) AS total
            FROM expenses
            WHERE user_id=?
              AND created_at >= datetime('now','-6 months')
            GROUP BY month
            ORDER BY month ASC
            """,
            (user_id,),
        ).fetchall()
        trend_months = [r["month"] for r in trend_rows]
        trend_totals = [safe_round_money(r["total"]) for r in trend_rows]

        # Spending insights from debt transactions (totals owed to others)
        members = get_members(user_id)
        member_ids = [m["id"] for m in members]
        debt_outgoing = {mid: 0.0 for mid in member_ids}
        debt_incoming = {mid: 0.0 for mid in member_ids}

        tx_rows = conn.execute(
            """
            SELECT from_member_id, to_member_id, amount, tx_type
            FROM transactions
            WHERE user_id=? AND tx_type IN ('debt','optimized')
            """,
            (user_id,),
        ).fetchall()
        for r in tx_rows:
            debt_outgoing[int(r["from_member_id"])] += float(r["amount"])
            debt_incoming[int(r["to_member_id"])] += float(r["amount"])

        conn.close()
        member_map = {m["id"]: m["name"] for m in members}
        top_spenders = sorted(debt_outgoing.items(), key=lambda kv: kv[1], reverse=True)[:3]
        top_receivers = sorted(debt_incoming.items(), key=lambda kv: kv[1], reverse=True)[:3]

        insights = {
            "top_spenders": [
                {"member": member_map[mid], "amount": safe_round_money(amt)} for mid, amt in top_spenders
            ],
            "top_receivers": [
                {"member": member_map[mid], "amount": safe_round_money(amt)} for mid, amt in top_receivers
            ],
        }

        return render_template(
            "analytics.html",
            theme=theme,
            categories=categories,
            category_totals=category_totals,
            trend_months=trend_months,
            trend_totals=trend_totals,
            insights=insights,
        )

    @app.get("/optimization")
    @login_required
    def optimization_page():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)

        conn = db_connect()
        members_rows = get_members(user_id)
        # Convert SQLite Row objects to plain dicts so Jinja `tojson` works reliably.
        members = [{"id": int(m["id"]), "name": m["name"]} for m in members_rows]

        active_edges = conn.execute(
            """
            SELECT from_member_id, to_member_id, amount
            FROM transactions
            WHERE user_id=? AND tx_type='debt' AND is_active=1
            """,
            (user_id,),
        ).fetchall()
        conn.close()

        edges = [
            {"from": int(r["from_member_id"]), "to": int(r["to_member_id"]), "amount": safe_round_money(r["amount"])}
            for r in active_edges
        ]

        return render_template(
            "optimization.html",
            theme=theme,
            members=members,
            edges=edges,
            complexity_notes=minimize_cash_flow.__doc__,
        )

    @app.post("/api/optimize")
    @login_required
    def api_optimize():
        user_id = current_user_id()
        assert user_id is not None

        conn = db_connect()

        members = get_members(user_id)
        member_ids = [m["id"] for m in members]
        member_map = {m["id"]: m["name"] for m in members}

        active_edges_rows = conn.execute(
            """
            SELECT from_member_id, to_member_id, amount
            FROM transactions
            WHERE user_id=? AND tx_type='debt' AND is_active=1
            """,
            (user_id,),
        ).fetchall()

        debts = [
            DebtEdge(int(r["from_member_id"]), int(r["to_member_id"]), float(r["amount"]))
            for r in active_edges_rows
        ]

        if not debts:
            conn.close()
            return jsonify(
                {
                    "ok": True,
                    "message": "No active debts to optimize.",
                    "optimized_transfers": [],
                    "batch_id": None,
                }
            )

        transfers = minimize_cash_flow(member_ids, debts)
        batch_id = uuid.uuid4().hex[:12]

        # Set all debt transactions to settled.
        conn.execute(
            """
            UPDATE transactions
            SET is_active=0
            WHERE user_id=? AND tx_type='debt' AND is_active=1
            """,
            (user_id,),
        )

        # Insert optimized transfers as settled transactions (for history).
        for debtor_id, creditor_id, amount in transfers:
            if amount <= 0:
                continue
            conn.execute(
                """
                INSERT INTO transactions
                (user_id, from_member_id, to_member_id, amount, expense_id, tx_type, batch_id, is_active, notes)
                VALUES (?, ?, ?, ?, NULL, 'optimized', ?, 0, ?)
                """,
                (user_id, int(debtor_id), int(creditor_id), float(amount), batch_id, "Debt optimization"),
            )

        conn.commit()

        # Recompute active edges after optimization (should be empty unless more debts arrive).
        edges_rows = conn.execute(
            """
            SELECT from_member_id, to_member_id, amount
            FROM transactions
            WHERE user_id=? AND tx_type='debt' AND is_active=1
            """,
            (user_id,),
        ).fetchall()

        conn.close()

        formatted = format_transfers(transfers)
        optimized_transfers = [
            {
                **t,
                "debtor_name": member_map.get(t["debtor_member_id"], "Unknown"),
                "creditor_name": member_map.get(t["creditor_member_id"], "Unknown"),
            }
            for t in formatted
        ]
        edges = [
            {"from": int(r["from_member_id"]), "to": int(r["to_member_id"]), "amount": safe_round_money(r["amount"])}
            for r in edges_rows
        ]

        return jsonify(
            {
                "ok": True,
                "message": "Optimization completed. Minimizing transfers!",
                "batch_id": batch_id,
                "optimized_transfers": optimized_transfers,
                "remaining_edges": edges,
            }
        )

    @app.post("/api/theme")
    @login_required
    def api_theme():
        user_id = current_user_id()
        assert user_id is not None
        theme = request.json.get("theme", "light") if request.is_json else request.form.get("theme", "light")
        theme = (theme or "light").lower()
        if theme not in ("light", "dark"):
            theme = "light"

        conn = db_connect()
        conn.execute(
            "UPDATE users SET theme_preference=? WHERE id=?",
            (theme, user_id),
        )
        conn.commit()
        conn.close()
        return jsonify({"ok": True, "theme": theme})

    @app.get("/settings")
    @login_required
    def settings_page():
        user_id = current_user_id()
        assert user_id is not None
        theme = get_user_theme(user_id)

        conn = db_connect()
        row = conn.execute(
            "SELECT display_name, theme_preference, notifications_enabled FROM users WHERE id=?",
            (user_id,),
        ).fetchone()
        conn.close()
        return render_template(
            "settings.html",
            theme=theme,
            display_name=row["display_name"],
            notifications_enabled=int(row["notifications_enabled"]),
        )

    @app.post("/settings")
    @login_required
    def settings_save():
        user_id = current_user_id()
        assert user_id is not None

        display_name = request.form.get("display_name", "").strip()
        notifications_enabled = request.form.get("notifications_enabled", "1")
        theme = request.form.get("theme_preference", "light").strip().lower()

        if not display_name or len(display_name) < 2:
            flash("Display name must be at least 2 characters.", "error")
            return redirect(url_for("settings_page"))

        if theme not in ("light", "dark"):
            theme = "light"

        try:
            notif = 1 if str(notifications_enabled) in ("1", "true", "on", "yes") else 0
        except Exception:
            notif = 1

        conn = db_connect()
        conn.execute(
            "UPDATE users SET display_name=?, notifications_enabled=?, theme_preference=? WHERE id=?",
            (display_name, notif, theme, user_id),
        )
        conn.commit()
        conn.close()

        flash("Settings updated.", "success")
        return redirect(url_for("settings_page"))

    @app.post("/settings/clear-data")
    @login_required
    def clear_user_data():
        """
        Clears all group data (members, expenses, transactions) for the current user.
        The user account remains intact.
        """
        user_id = current_user_id()
        assert user_id is not None

        conn = db_connect()
        # Delete in dependency-safe order.
        conn.execute("DELETE FROM transactions WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM expenses WHERE user_id=?", (user_id,))
        conn.execute("DELETE FROM members WHERE user_id=?", (user_id,))
        conn.commit()
        conn.close()

        flash("All expenses, members, and transactions were cleared.", "success")
        return redirect(url_for("dashboard"))

    # Simple endpoint for frontend "graph + greedy" explanations.
    @app.get("/api/algorithm-notes")
    def api_algorithm_notes():
        return jsonify(
            {
                "time_space": {
                    "time": "O(n_debts + n_members log n_members)",
                    "space": "O(n_members)",
                }
            }
        )


app = create_app()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug = os.environ.get("FLASK_DEBUG", "1") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug)

