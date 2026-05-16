import os
import sqlite3
from functools import wraps
from pathlib import Path

from flask import Flask, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash


BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "task_manager.db"

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-me")


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exception):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS tasks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            status TEXT NOT NULL DEFAULT 'todo',
            priority TEXT NOT NULL DEFAULT 'medium',
            due_date TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );
        """
    )
    db.commit()


def login_required(view):
    @wraps(view)
    def wrapped_view(*args, **kwargs):
        if session.get("user_id") is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login"))
        return view(*args, **kwargs)

    return wrapped_view


def get_current_user():
    user_id = session.get("user_id")
    if user_id is None:
        return None
    db = get_db()
    return db.execute(
        "SELECT id, username, email, created_at FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()


@app.before_request
def load_logged_in_user():
    g.user = get_current_user()


def serialize_task(row):
    return {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"] or "",
        "status": row["status"],
        "priority": row["priority"],
        "due_date": row["due_date"] or "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def fetch_user_tasks(user_id):
    db = get_db()
    rows = db.execute(
        """
        SELECT id, title, description, status, priority, due_date, created_at, updated_at
        FROM tasks
        WHERE user_id = ?
        ORDER BY
            CASE status
                WHEN 'in_progress' THEN 1
                WHEN 'todo' THEN 2
                WHEN 'done' THEN 3
            END,
            CASE priority
                WHEN 'high' THEN 1
                WHEN 'medium' THEN 2
                WHEN 'low' THEN 3
            END,
            COALESCE(due_date, '9999-12-31'),
            updated_at DESC
        """,
        (user_id,),
    ).fetchall()
    return [serialize_task(row) for row in rows]


def fetch_task_or_404(task_id, user_id):
    db = get_db()
    task = db.execute(
        """
        SELECT id, title, description, status, priority, due_date, created_at, updated_at
        FROM tasks
        WHERE id = ? AND user_id = ?
        """,
        (task_id, user_id),
    ).fetchone()
    return task


@app.route("/")
def index():
    if g.user:
        return redirect(url_for("dashboard"))
    return render_template("home.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not email or not password:
            flash("Username, email, and password are required.", "error")
        elif password != confirm_password:
            flash("Passwords do not match.", "error")
        elif len(password) < 6:
            flash("Password must be at least 6 characters long.", "error")
        else:
            db = get_db()
            existing_user = db.execute(
                "SELECT id FROM users WHERE username = ? OR email = ?",
                (username, email),
            ).fetchone()
            if existing_user:
                flash("A user with that username or email already exists.", "error")
            else:
                db.execute(
                    "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                    (username, email, generate_password_hash(password)),
                )
                db.commit()
                flash("Account created. Please log in.", "success")
                return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute(
            "SELECT id, username, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Invalid email or password.", "error")
        else:
            session.clear()
            session["user_id"] = user["id"]
            flash(f"Welcome back, {user['username']}!", "success")
            return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have been logged out.", "info")
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    tasks = fetch_user_tasks(session["user_id"])
    return render_template("dashboard.html", tasks=tasks)


@app.route("/api/tasks", methods=["GET"])
@login_required
def get_tasks():
    return jsonify({"tasks": fetch_user_tasks(session["user_id"])})


@app.route("/api/tasks", methods=["POST"])
@login_required
def create_task():
    data = request.get_json(silent=True) or request.form

    title = str(data.get("title", "")).strip()
    description = str(data.get("description", "")).strip()
    status = str(data.get("status", "todo")).strip()
    priority = str(data.get("priority", "medium")).strip()
    due_date = str(data.get("due_date", "")).strip() or None

    if not title:
        return jsonify({"error": "Task title is required."}), 400

    if status not in {"todo", "in_progress", "done"}:
        return jsonify({"error": "Invalid task status."}), 400

    if priority not in {"low", "medium", "high"}:
        return jsonify({"error": "Invalid task priority."}), 400

    db = get_db()
    cursor = db.execute(
        """
        INSERT INTO tasks (user_id, title, description, status, priority, due_date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (session["user_id"], title, description, status, priority, due_date),
    )
    db.commit()
    task = fetch_task_or_404(cursor.lastrowid, session["user_id"])
    return jsonify({"message": "Task created successfully.", "task": serialize_task(task)}), 201


@app.route("/api/tasks/<int:task_id>", methods=["PUT"])
@login_required
def update_task(task_id):
    task = fetch_task_or_404(task_id, session["user_id"])
    if task is None:
        return jsonify({"error": "Task not found."}), 404

    data = request.get_json(silent=True) or {}
    title = str(data.get("title", task["title"])).strip()
    description = str(data.get("description", task["description"] or "")).strip()
    status = str(data.get("status", task["status"])).strip()
    priority = str(data.get("priority", task["priority"])).strip()
    due_date = str(data.get("due_date", task["due_date"] or "")).strip() or None

    if not title:
        return jsonify({"error": "Task title is required."}), 400

    if status not in {"todo", "in_progress", "done"}:
        return jsonify({"error": "Invalid task status."}), 400

    if priority not in {"low", "medium", "high"}:
        return jsonify({"error": "Invalid task priority."}), 400

    db = get_db()
    db.execute(
        """
        UPDATE tasks
        SET title = ?, description = ?, status = ?, priority = ?, due_date = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE id = ? AND user_id = ?
        """,
        (title, description, status, priority, due_date, task_id, session["user_id"]),
    )
    db.commit()
    updated_task = fetch_task_or_404(task_id, session["user_id"])
    return jsonify({"message": "Task updated successfully.", "task": serialize_task(updated_task)})


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
@login_required
def delete_task(task_id):
    task = fetch_task_or_404(task_id, session["user_id"])
    if task is None:
        return jsonify({"error": "Task not found."}), 404

    db = get_db()
    db.execute("DELETE FROM tasks WHERE id = ? AND user_id = ?", (task_id, session["user_id"]))
    db.commit()
    return jsonify({"message": "Task deleted successfully."})


@app.route("/api/tasks/<int:task_id>/status", methods=["PATCH"])
@login_required
def update_task_status(task_id):
    task = fetch_task_or_404(task_id, session["user_id"])
    if task is None:
        return jsonify({"error": "Task not found."}), 404

    data = request.get_json(silent=True) or {}
    status = str(data.get("status", "")).strip()
    if status not in {"todo", "in_progress", "done"}:
        return jsonify({"error": "Invalid task status."}), 400

    db = get_db()
    db.execute(
        """
        UPDATE tasks
        SET status = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ? AND user_id = ?
        """,
        (status, task_id, session["user_id"]),
    )
    db.commit()
    updated_task = fetch_task_or_404(task_id, session["user_id"])
    return jsonify({"message": "Task status updated.", "task": serialize_task(updated_task)})


with app.app_context():
    init_db()


if __name__ == "__main__":
    app.run(debug=True)
