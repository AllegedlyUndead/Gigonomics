import csv
import hashlib
import hmac
import io
import ipaddress
import os
import re
import secrets
import smtplib
import ssl
import sqlite3
import sys
import threading
import time
import uuid
from urllib.parse import urlsplit
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from email.message import EmailMessage

from flask import (Flask, abort, flash, g, jsonify, redirect, render_template, request, session,
                   send_file, send_from_directory, url_for)

from flask.sessions import SecureCookieSessionInterface
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

import ocr

DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(os.path.abspath(__file__)), "data"))
DB_PATH = os.path.join(DATA_DIR, "mileage.db")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
PORT = int(os.environ.get("PORT", "8080"))

CATEGORIES = ["business", "medical", "moving", "charity"]
EXPENSE_TYPES = {"supplies": "Supplies & equipment", "tolls": "Tolls", "parking": "Parking", "other": "Other"}
PLATFORM_LIST = [
    ("flex",      "Amazon Flex",    "Flex",      "#146eb4", "#4a9be0"),
    ("spark",     "Walmart Spark",  "Spark",     "#e8a600", "#ffc220"),
    ("doordash",  "DoorDash",       "DoorDash",  "#ff3008", "#ff4a2a"),
    ("ubereats",  "Uber Eats",      "Uber Eats", "#06c167", "#06c167"),
    ("uber",      "Uber (rides)",   "Uber",      "#000000", "#e8e8e8"),
    ("lyft",      "Lyft",           "Lyft",      "#ff00bf", "#ff3dcc"),
    ("instacart", "Instacart",      "Instacart", "#ff7009", "#ff7a1f"),
    ("veho",      "Veho",           "Veho",      "#ff5a1f", "#ff6a33"),
    ("grubhub",   "Grubhub",        "Grubhub",   "#ff5602", "#ff6a1f"),
    ("shipt",     "Shipt",          "Shipt",     "#23cc6b", "#23cc6b"),
    ("roadie",    "Roadie",         "Roadie",    None, None),
    ("gopuff",    "Gopuff",         "Gopuff",    "#00a4ff", "#1fb0ff"),
    ("other",     "Other gig work", "Other",     None, None),
]
PLATFORMS = [p[0] for p in PLATFORM_LIST]
PLATFORM_NAMES = {p[0]: p[2] for p in PLATFORM_LIST}
PLATFORM_FULL = {p[0]: p[1] for p in PLATFORM_LIST}


def platform_name(key):
    return PLATFORM_NAMES.get(key, key.title())

OTHER_COLOR = ("#8a8780", "#77756f")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".heic", ".bmp", ".gif"}

DEFAULT_RATES = {
    2024: {"business": 0.67, "medical": 0.21, "moving": 0.21, "charity": 0.14},
    2025: {"business": 0.70, "medical": 0.21, "moving": 0.21, "charity": 0.14},
    2026: {"business": 0.725, "medical": 0.205, "moving": 0.205, "charity": 0.14},
}

DEFAULT_SETTINGS = {
    "mpg": "25",
    "gas_price": "3.00",
    "weekly_goal": "400",
    "work_days": "3",
    "dashboard_year": "current",
    "phone_pct": "50",
    "phone_provider": "",
    "theme": "auto",
    "platforms": "flex,spark",
    "block_timer": "0",
}
THEMES = ("light", "dark", "auto")
SERVER_SETTINGS = ("smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_password", "smtp_from")
INVITE_DAYS = 7
RESET_CODE_MINUTES = 15

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 7 * 24 * 3600
_STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
STATIC_VERSION = str(int(max((os.path.getmtime(os.path.join(_STATIC_DIR, f)) for f in os.listdir(_STATIC_DIR)), default=0)))
with open(os.path.join(_STATIC_DIR, "favicon.svg")) as _fh:
    LOGO_SVG = _fh.read().replace("<svg ", '<svg aria-hidden="true" ', 1)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = 30 * 24 * 3600
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def _load_secret_key():
    env = os.environ.get("SECRET_KEY", "")
    if env and not env.startswith("change-"):
        return env
    os.makedirs(DATA_DIR, exist_ok=True)
    path = os.path.join(DATA_DIR, ".secret_key")
    if not os.path.exists(path):
        with open(path, "w") as fh:
            fh.write(secrets.token_hex(32))
    with open(path) as fh:
        return fh.read().strip()


app.secret_key = _load_secret_key()


class _SessionInterface(SecureCookieSessionInterface):
    def get_cookie_secure(self, app_):
        return request.is_secure


app.session_interface = _SessionInterface()


def get_db():
    if "db" not in g:
        os.makedirs(DATA_DIR, exist_ok=True)
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    db = sqlite3.connect(DB_PATH)
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS trips (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            trip_date   TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            category    TEXT NOT NULL DEFAULT 'business',
            start_odo   REAL,
            end_odo     REAL,
            miles       REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rates (
            year     INTEGER NOT NULL,
            category TEXT NOT NULL,
            rate     REAL NOT NULL,
            PRIMARY KEY (year, category)
        );
        CREATE TABLE IF NOT EXISTS phone_bills (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_month   TEXT NOT NULL,
            provider     TEXT NOT NULL DEFAULT '',
            amount       REAL NOT NULL,
            business_pct REAL NOT NULL,
            notes        TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS blocks (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            work_date  TEXT NOT NULL,
            platform   TEXT NOT NULL DEFAULT 'flex',
            start_time TEXT NOT NULL DEFAULT '',
            end_time   TEXT NOT NULL DEFAULT '',
            hours      REAL NOT NULL DEFAULT 0,
            gross      REAL NOT NULL DEFAULT 0,
            tips       REAL NOT NULL DEFAULT 0,
            miles      REAL NOT NULL DEFAULT 0,
            image      TEXT NOT NULL DEFAULT '',
            notes      TEXT NOT NULL DEFAULT ''
        );
        """
    )
    db.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            username     TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email        TEXT NOT NULL DEFAULT '',
            pw_hash      TEXT NOT NULL,
            is_admin     INTEGER NOT NULL DEFAULT 0,
            created_at   TEXT NOT NULL,
            last_login   TEXT NOT NULL DEFAULT '',
            auth_version INTEGER NOT NULL DEFAULT 1,
            must_change  INTEGER NOT NULL DEFAULT 0,
            notice       TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS user_settings (
            user_id INTEGER NOT NULL,
            key     TEXT NOT NULL,
            value   TEXT NOT NULL,
            PRIMARY KEY (user_id, key)
        );
        CREATE TABLE IF NOT EXISTS invites (
            token      TEXT PRIMARY KEY,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            note       TEXT NOT NULL DEFAULT '',
            used_by    INTEGER,
            used_at    TEXT
        );
        CREATE TABLE IF NOT EXISTS expenses (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id      INTEGER NOT NULL,
            exp_date     TEXT NOT NULL,
            item         TEXT NOT NULL DEFAULT '',
            category     TEXT NOT NULL DEFAULT 'supplies',
            amount       REAL NOT NULL,
            business_pct REAL NOT NULL DEFAULT 100,
            receipt      TEXT NOT NULL DEFAULT '',
            notes        TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS ix_expenses_user ON expenses(user_id, exp_date);
        CREATE TABLE IF NOT EXISTS timers (
            user_id    INTEGER PRIMARY KEY,
            platform   TEXT NOT NULL,
            started_at TEXT NOT NULL,
            start_odo  REAL,
            ended_at   TEXT,
            end_odo    REAL
        );
        CREATE TABLE IF NOT EXISTS reset_codes (
            user_id    INTEGER PRIMARY KEY,
            code_hash  TEXT NOT NULL,
            expires_at REAL NOT NULL,
            attempts   INTEGER NOT NULL DEFAULT 0,
            sent_at    REAL NOT NULL
        );
        """
    )
    def add_col(table, col, decl):
        if col not in [r[1] for r in db.execute(f"PRAGMA table_info({table})")]:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
    add_col("trips", "block_id", "INTEGER")
    for t in ("trips", "blocks", "phone_bills"):
        add_col(t, "user_id", "INTEGER")
    add_col("blocks", "start_odo", "REAL")
    add_col("blocks", "end_odo", "REAL")
    db.executescript(
        """
        CREATE INDEX IF NOT EXISTS ix_trips_user  ON trips(user_id, trip_date);
        CREATE INDEX IF NOT EXISTS ix_blocks_user ON blocks(user_id, work_date);
        CREATE INDEX IF NOT EXISTS ix_phone_user  ON phone_bills(user_id, bill_month);
        """
    )
    if not db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
        old = dict(db.execute("SELECT key, value FROM settings WHERE key IN ('auth_user','auth_hash')").fetchall())
        if old.get("auth_user") and old.get("auth_hash"):
            cur = db.execute("INSERT INTO users (username, pw_hash, is_admin, created_at) VALUES (?,?,1,?)",
                             (old["auth_user"], old["auth_hash"], _now()))
            claim_old_data(db, cur.lastrowid)
            db.execute("DELETE FROM settings WHERE key IN ('auth_user','auth_hash','auth_version')")
    for year, cats in DEFAULT_RATES.items():
        for cat, rate in cats.items():
            db.execute("INSERT OR IGNORE INTO rates (year, category, rate) VALUES (?, ?, ?)", (year, cat, rate))
    db.commit()
    db.close()


def _now():
    return datetime.now().isoformat(timespec="seconds")


def claim_old_data(db, user_id):
    for t in ("trips", "blocks", "phone_bills"):
        db.execute(f"UPDATE {t} SET user_id=? WHERE user_id IS NULL", (user_id,))
    for k in DEFAULT_SETTINGS:
        r = db.execute("SELECT value FROM settings WHERE key=?", (k,)).fetchone()
        if r:
            db.execute("INSERT OR IGNORE INTO user_settings (user_id, key, value) VALUES (?,?,?)", (user_id, k, r[0]))
            db.execute("DELETE FROM settings WHERE key=?", (k,))
    if os.path.isdir(UPLOAD_DIR):
        for name in os.listdir(UPLOAD_DIR):
            if not name.startswith("u"):
                new = f"u{user_id}_{name}"
                os.rename(os.path.join(UPLOAD_DIR, name), os.path.join(UPLOAD_DIR, new))
                db.execute("UPDATE blocks SET image=? WHERE image=? AND user_id=?", (new, name, user_id))


def money(v, places=2):
    return ("-$" if v < 0 else "$") + f"{abs(v):,.{places}f}"


app.jinja_env.globals.update(money2=money, money0=lambda v: money(v, 0))


@app.context_processor
def inject_globals():
    user = g.get("user")
    theme = get_setting("theme") if user else "auto"
    return {"theme": theme if theme in THEMES else "light", "platform_list": PLATFORM_LIST,
            "other_color": OTHER_COLOR, "me": user, "logo_svg": LOGO_SVG, "static_v": STATIC_VERSION}


LOGIN_FAILS = {}
ALL_FAILS = []
FORGOT_HITS = {}
MAX_FAILS, MAX_ALL_FAILS, LOCK_SECONDS = 5, 20, 300
OPEN_ENDPOINTS = {"login", "logout", "static", "setup", "join", "forgot", "reset_password"}


def uid():
    return g.user["id"]


def get_user(user_id):
    return get_db().execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()


def find_user(name_or_email):
    v = (name_or_email or "").strip()
    if not v:
        return None
    db = get_db()
    u = db.execute("SELECT * FROM users WHERE username=?", (v,)).fetchone()
    if u is None and "@" in v:
        rows = db.execute("SELECT * FROM users WHERE lower(email)=lower(?)", (v,)).fetchall()
        u = rows[0] if len(rows) == 1 else None
    return u


def any_users():
    return get_db().execute("SELECT 1 FROM users LIMIT 1").fetchone() is not None


def login_session(user):
    session.clear()
    session["uid"] = user["id"]
    session["av"] = user["auth_version"]
    get_db().execute("UPDATE users SET last_login=? WHERE id=?", (_now(), user["id"]))
    get_db().commit()


def valid_username(name):
    return 1 <= len(name) <= 40 and all(c.isalnum() or c in "._-" for c in name)


EMAIL_RE = re.compile(r"[^@\s,;<>\"']+@[^@\s,;<>\"']+\.[^@\s,;<>\"'.]+")


def valid_email(email):
    return email == "" or (len(email) <= 120 and EMAIL_RE.fullmatch(email) is not None)


def account_error(name, email, pw, pw2, user_id=None, need_pw=True):
    taken = get_db().execute("SELECT 1 FROM users WHERE username=? AND id IS NOT ?", (name, user_id)).fetchone()
    if not valid_username(name):
        return "Usernames can use letters, numbers, dots, dashes and underscores (up to 40)."
    if taken:
        return "That username is taken - try another."
    if not valid_email(email):
        return "That email address doesn't look right."
    if need_pw and not pw:
        return "Choose a new password."
    if pw and len(pw) < 8:
        return "Use a password of at least 8 characters."
    if pw != pw2:
        return "The two passwords don't match."
    return None


def account_form():
    f = request.form
    return ((f.get("username") or "").strip(), (f.get("email") or "").strip(),
            f.get("password") or "", f.get("password2") or "")


@app.before_request
def block_cross_site_posts():
    if request.method != "POST":
        return None
    site = request.headers.get("Sec-Fetch-Site")
    if site:
        if site not in ("same-origin", "none"):
            abort(403)
        return None
    origin = request.headers.get("Origin")
    if origin and urlsplit(origin).netloc not in (request.host, request.headers.get("Host")):
        abort(403)
    return None


@app.after_request
def security_headers(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    resp.headers.setdefault("Content-Security-Policy", "frame-ancestors 'none'; object-src 'none'; base-uri 'self'")
    return resp


@app.before_request
def require_login():
    g.user = None
    if request.endpoint == "static":
        return None
    if not any_users():
        return None if request.endpoint == "setup" else redirect(url_for("setup"))
    u = get_user(session.get("uid")) if session.get("uid") else None
    if u is not None and session.get("av") == u["auth_version"]:
        g.user = u
        if u["must_change"] and request.endpoint not in ("settings_page", "logout"):
            flash("Please choose a new password to continue.")
            return redirect(url_for("settings_page", _anchor="account"))
        return None
    if request.endpoint in OPEN_ENDPOINTS:
        return None
    session.clear()
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify(ok=False, error="Signed out - reload the page and sign in."), 401
    nxt = request.path if request.method == "GET" else url_for("dashboard")
    if request.method == "GET" and request.query_string:
        nxt = request.full_path
    return redirect(url_for("login", next=nxt))


def admin_only():
    if not (g.user and g.user["is_admin"]):
        abort(403)


def _recent(stamps, seconds=LOCK_SECONDS):
    cutoff = time.time() - seconds
    stamps[:] = [t for t in stamps if t > cutoff]
    return stamps


def _locked(ip):
    return len(_recent(LOGIN_FAILS.setdefault(ip, []))) >= MAX_FAILS or len(_recent(ALL_FAILS)) >= MAX_ALL_FAILS


def _fail(ip):
    if len(LOGIN_FAILS) > 5000:
        for k in [k for k, v in LOGIN_FAILS.items() if not _recent(v)]:
            LOGIN_FAILS.pop(k, None)
    LOGIN_FAILS.setdefault(ip, []).append(time.time())
    ALL_FAILS.append(time.time())
    time.sleep(0.5)


DUMMY_HASH = generate_password_hash(secrets.token_hex(16))


def password_ok(user, pw):
    if user is None:
        check_password_hash(DUMMY_HASH, pw)
        return False
    return check_password_hash(user["pw_hash"], pw)


def _safe_next(nxt):
    if not nxt or any(c in nxt for c in "\\\t\r\n") or any(ord(c) < 32 for c in nxt):
        return url_for("dashboard")
    parts = urlsplit(nxt)
    if not nxt.startswith("/") or nxt.startswith("//") or parts.scheme or parts.netloc:
        return url_for("dashboard")
    return nxt


def _is_local_request():
    peer = request.environ.get("werkzeug.proxy_fix.orig", {}).get("REMOTE_ADDR", request.remote_addr)
    try:
        return all(ipaddress.ip_address(a or "").is_private or ipaddress.ip_address(a or "").is_loopback
                   for a in (peer, request.remote_addr))
    except ValueError:
        return False


def _setup_code():
    path = os.path.join(DATA_DIR, "setup-code.txt")
    if not os.path.exists(path):
        with open(path, "w") as fh:
            fh.write(secrets.token_hex(4))
    with open(path) as fh:
        return fh.read().strip()


@app.route("/setup", methods=["GET", "POST"])
def setup():
    if any_users():
        return redirect(url_for("login"))
    need_code = not _is_local_request()
    error = None
    if request.method == "POST":
        name, email, pw, pw2 = account_form()
        if need_code and (request.form.get("code") or "").strip() != _setup_code():
            error = "That setup code isn't right. It's in the setup-code.txt file in the app's data folder."
        else:
            error = account_error(name, email, pw, pw2)
        if not error:
            db = get_db()
            cur = db.execute("INSERT INTO users (username, email, pw_hash, is_admin, created_at) VALUES (?,?,?,1,?)",
                             (name, email, generate_password_hash(pw), _now()))
            claim_old_data(db, cur.lastrowid)
            db.commit()
            try:
                os.remove(os.path.join(DATA_DIR, "setup-code.txt"))
            except OSError:
                pass
            login_session(get_user(cur.lastrowid))
            session.permanent = True
            flash(f"Welcome, {name}! You're the admin. Invite people from Settings.")
            return redirect(url_for("dashboard"))
    if need_code:
        _setup_code()
    return render_template("setup.html", error=error, need_code=need_code, hide_nav=True)


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("dashboard"))
    error = None
    ip = request.remote_addr or "?"
    nxt = _safe_next(request.values.get("next"))
    if request.method == "POST":
        if _locked(ip):
            error = "Too many failed attempts. Wait 5 minutes and try again."
        else:
            u = find_user(request.form.get("username"))
            if password_ok(u, request.form.get("password") or ""):
                LOGIN_FAILS.pop(ip, None)
                login_session(u)
                session.permanent = bool(request.form.get("remember"))
                return redirect(nxt)
            _fail(ip)
            error = "Wrong username or password."
    return render_template("login.html", error=error, next=nxt, hide_nav=True, can_email=smtp_ready())


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/join/<token>", methods=["GET", "POST"])
def join(token):
    db = get_db()
    inv = db.execute("SELECT * FROM invites WHERE token=?", (token,)).fetchone()
    problem = None
    if inv is None:
        problem = "This invite link isn't valid. Ask for a new one."
    elif inv["used_by"]:
        problem = "This invite link has already been used. Ask for a new one."
    elif inv["expires_at"] < _now():
        problem = "This invite link has expired. Ask for a new one."
    error = None
    if not problem and request.method == "POST":
        name, email, pw, pw2 = account_form()
        error = account_error(name, email, pw, pw2)
        if not error:
            cur = db.execute("INSERT INTO users (username, email, pw_hash, is_admin, created_at) VALUES (?,?,?,0,?)",
                             (name, email, generate_password_hash(pw), _now()))
            used = db.execute("UPDATE invites SET used_by=?, used_at=? WHERE token=? AND used_by IS NULL",
                              (cur.lastrowid, _now(), token)).rowcount
            if not used:
                db.rollback()
                problem = "This invite link has already been used. Ask for a new one."
            else:
                db.commit()
                login_session(get_user(cur.lastrowid))
                session.permanent = True
                flash(f"Welcome to Gigonomics, {name}! Pick your gig apps in Settings to get started.")
                return redirect(url_for("settings_page"))
    return render_template("join.html", problem=problem, error=error, hide_nav=True,
                           note=inv["note"] if inv else "", can_email=smtp_ready())


def server_setting(key, default=""):
    r = get_db().execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_server_setting(key, value):
    get_db().execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, str(value)))


def smtp_ready():
    return bool(server_setting("smtp_host") and server_setting("smtp_from"))


def send_email(to, subject, body, smtp=None):
    cfg = smtp or {k: server_setting(k) for k in SERVER_SETTINGS}
    msg = EmailMessage()
    msg["From"] = cfg["smtp_from"]
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    host, port = cfg["smtp_host"], int(cfg["smtp_port"] or 587)
    security, user, pw = cfg["smtp_security"] or "starttls", cfg["smtp_user"], cfg["smtp_password"]
    ctx = ssl.create_default_context()
    if security == "ssl":
        server = smtplib.SMTP_SSL(host, port, context=ctx, timeout=20)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
        if security == "starttls":
            server.starttls(context=ctx)
    try:
        if user:
            server.login(user, pw)
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def _code_hash(user_id, code):
    return hmac.new(app.secret_key.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def send_reset_code(u, background=False):
    db = get_db()
    row = db.execute("SELECT sent_at FROM reset_codes WHERE user_id=?", (u["id"],)).fetchone()
    if row and time.time() - row["sent_at"] < 60:
        return True
    code = f"{secrets.randbelow(10**6):06d}"
    db.execute("INSERT OR REPLACE INTO reset_codes (user_id, code_hash, expires_at, attempts, sent_at) VALUES (?,?,?,0,?)",
               (u["id"], _code_hash(u["id"], code), time.time() + RESET_CODE_MINUTES * 60, time.time()))
    db.commit()
    args = (u["email"], f"Your Gigonomics reset code: {code}",
            f"Hi {u['username']},\n\nYour Gigonomics password reset code is:\n\n    {code}\n\n"
            f"It works for {RESET_CODE_MINUTES} minutes. If you didn't ask to reset your password, "
            f"you can ignore this email - your password hasn't changed.\n")
    if not background:
        send_email(*args)
        return True
    smtp = {k: server_setting(k) for k in SERVER_SETTINGS}

    def run():
        try:
            send_email(*args, smtp=smtp)
        except Exception:
            app.logger.exception("Couldn't send reset email")
    threading.Thread(target=run, daemon=True).start()
    return True


@app.route("/forgot", methods=["GET", "POST"])
def forgot():
    if not smtp_ready():
        return render_template("forgot.html", no_email=True, hide_nav=True)
    if request.method == "POST":
        ip = request.remote_addr or "?"
        who = (request.form.get("who") or "").strip()
        if len(_recent(FORGOT_HITS.setdefault(ip, []), 900)) >= 5:
            flash("Too many reset requests. Wait 15 minutes and try again.")
            return redirect(url_for("forgot"))
        FORGOT_HITS[ip].append(time.time())
        u = find_user(who)
        if u and u["email"]:
            send_reset_code(u, background=True)
        return redirect(url_for("reset_password", who=who))
    return render_template("forgot.html", no_email=False, hide_nav=True)


@app.route("/reset", methods=["GET", "POST"])
def reset_password():
    who = (request.values.get("who") or "").strip()
    error = None
    if request.method == "POST":
        ip = request.remote_addr or "?"
        code = (request.form.get("code") or "").strip().replace(" ", "")
        pw, pw2 = request.form.get("password") or "", request.form.get("password2") or ""
        u = find_user(who)
        db = get_db()
        row = db.execute("SELECT * FROM reset_codes WHERE user_id=?", (u["id"],)).fetchone() if u else None
        if _locked(ip):
            error = "Too many failed attempts. Wait 5 minutes and try again."
        elif len(pw) < 8:
            error = "Use a password of at least 8 characters."
        elif pw != pw2:
            error = "The two passwords don't match."
        elif not row or row["expires_at"] < time.time() or row["attempts"] >= 5:
            _fail(ip)
            error = "That code isn't valid any more. Request a new one."
        elif not secrets.compare_digest(row["code_hash"], _code_hash(u["id"], code)):
            db.execute("UPDATE reset_codes SET attempts=attempts+1 WHERE user_id=?", (u["id"],))
            db.commit()
            _fail(ip)
            error = "That code isn't right. Check the email and try again."
        else:
            db.execute("UPDATE users SET pw_hash=?, must_change=0, auth_version=auth_version+1 WHERE id=?",
                       (generate_password_hash(pw), u["id"]))
            db.execute("DELETE FROM reset_codes WHERE user_id=?", (u["id"],))
            db.commit()
            login_session(get_user(u["id"]))
            flash("Password changed. Any other devices will need to sign in again.")
            return redirect(url_for("dashboard"))
    return render_template("reset.html", who=who, error=error, hide_nav=True)


@app.post("/notice/dismiss")
def dismiss_notice():
    get_db().execute("UPDATE users SET notice='' WHERE id=?", (uid(),))
    get_db().commit()
    ref = urlsplit(request.referrer or "")
    return redirect(_safe_next(ref.path) if ref.netloc == request.host else url_for("dashboard"))


def enabled_platforms():
    chosen = set((get_setting("platforms") or "").split(","))
    out = [k for k in PLATFORMS if k in chosen]
    return out or ["flex"]


def cents(a, b, divide=1):
    exact = Decimal(str(a)) * Decimal(str(b)) / divide
    return float(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def to_float(v):
    v = (str(v) if v is not None else "").replace(",", "").replace("$", "").strip()
    return float(v) if v else None


def get_setting(key, default=None):
    if key in SERVER_SETTINGS:
        return server_setting(key, default or "")
    if g.get("user"):
        r = get_db().execute("SELECT value FROM user_settings WHERE user_id=? AND key=?", (uid(), key)).fetchone()
        if r:
            return r["value"]
    return default if default is not None else DEFAULT_SETTINGS.get(key, "")


def set_setting(key, value):
    if key in SERVER_SETTINGS:
        return set_server_setting(key, value)
    get_db().execute("INSERT OR REPLACE INTO user_settings (user_id, key, value) VALUES (?,?,?)", (uid(), key, str(value)))


def num_setting(key):
    try:
        return float(get_setting(key))
    except (TypeError, ValueError):
        return float(DEFAULT_SETTINGS[key])


def parse_date(s, fallback=None):
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return fallback


def dashboard_year():
    v = get_setting("dashboard_year")
    try:
        return int(v)
    except (TypeError, ValueError):
        return date.today().year


def rate_table():
    out = {}
    for r in get_db().execute("SELECT year, category, rate FROM rates ORDER BY year"):
        out.setdefault(r["year"], {})[r["category"]] = r["rate"]
    return out


def rate_for(rates, year, category):
    if year in rates and category in rates[year]:
        return rates[year][category], True
    earlier = [y for y in rates if y <= year and category in rates[y]]
    if earlier:
        return rates[max(earlier)][category], False
    return 0.0, False


def years_available():
    db = get_db()
    ys = {date.today().year, *rate_table()}
    for table, col in (("trips", "trip_date"), ("phone_bills", "bill_month"), ("blocks", "work_date"), ("expenses", "exp_date")):
        ys.update(int(r[0]) for r in db.execute(f"SELECT DISTINCT substr({col},1,4) FROM {table} WHERE user_id=?", (uid(),)))
    return sorted(ys, reverse=True)


def trip_rows(where, params):
    rates = rate_table()
    rows = get_db().execute(f"SELECT * FROM trips WHERE user_id=? AND ({where}) ORDER BY trip_date, id",
                            (uid(), *params)).fetchall()
    out = []
    for r in rows:
        rate, exact = rate_for(rates, int(r["trip_date"][:4]), r["category"])
        out.append({**dict(r), "rate": rate, "rate_exact": exact, "amount": cents(r["miles"], rate)})
    return out


def load_rows(year):
    return trip_rows("substr(trip_date,1,4)=?", (str(year),))


def summarize(rows):
    summary = {c: {"miles": 0.0, "amount": 0.0, "trips": 0} for c in CATEGORIES}
    for r in rows:
        s = summary.setdefault(r["category"], {"miles": 0.0, "amount": 0.0, "trips": 0})
        s["miles"] += r["miles"]
        s["amount"] += r["amount"]
        s["trips"] += 1
    total = {"miles": sum(s["miles"] for s in summary.values()),
             "amount": round(sum(s["amount"] for s in summary.values()), 2), "trips": len(rows)}
    return summary, total


def gas_cost(miles, mpg, price):
    return round(miles / mpg * price, 2) if mpg > 0 else 0.0


def block_rows(where="1=1", params=(), order="work_date, start_time, id"):
    mpg, price = num_setting("mpg"), num_setting("gas_price")
    out = []
    for r in get_db().execute(f"SELECT * FROM blocks WHERE user_id=? AND ({where}) ORDER BY {order}",
                              (uid(), *params)).fetchall():
        gas = gas_cost(r["miles"], mpg, price)
        net = round(r["gross"] - gas, 2)
        out.append({**dict(r), "gas": gas, "net": net,
                    "net_hr": round(net / r["hours"], 2) if r["hours"] else None,
                    "platform_name": platform_name(r["platform"]),
                    "date_short": _short_date(r["work_date"])})
    return out


def _short_date(iso):
    d = parse_date(iso)
    return f"{d.strftime('%a')} {d.month}/{d.day}" if d else iso


def sync_block_trip(block_id):
    db = get_db()
    b = db.execute("SELECT * FROM blocks WHERE id=? AND user_id=?", (block_id, uid())).fetchone()
    trip = db.execute("SELECT id FROM trips WHERE block_id=? AND user_id=?", (block_id, uid())).fetchone()
    if b is None or not b["miles"]:
        if trip:
            db.execute("DELETE FROM trips WHERE id=? AND user_id=?", (trip["id"], uid()))
        return
    desc = f'{platform_name(b["platform"])} block'
    if b["start_time"] and b["end_time"]:
        desc += f' {b["start_time"]}-{b["end_time"]}'
    if trip:
        db.execute("UPDATE trips SET trip_date=?, miles=?, description=?, start_odo=?, end_odo=? WHERE id=? AND user_id=?",
                   (b["work_date"], b["miles"], desc, b["start_odo"], b["end_odo"], trip["id"], uid()))
    else:
        db.execute("INSERT INTO trips (trip_date, description, category, miles, start_odo, end_odo, block_id, user_id) "
                   "VALUES (?,?,?,?,?,?,?,?)",
                   (b["work_date"], desc, "business", b["miles"], b["start_odo"], b["end_odo"], block_id, uid()))


def hours_between(start, end):
    try:
        s = datetime.strptime(start, "%H:%M")
        e = datetime.strptime(end, "%H:%M")
    except (TypeError, ValueError):
        return None
    mins = (e - s).seconds // 60
    return round(mins / 60, 2) if mins else None


def pct_rows(table, date_col, year):
    rows = get_db().execute(f"SELECT * FROM {table} WHERE user_id=? AND substr({date_col},1,4)=? ORDER BY {date_col}, id",
                            (uid(), str(year))).fetchall()
    out = []
    for r in rows:
        ded = cents(r["amount"], r["business_pct"], 100)
        out.append({**dict(r), "deduction": ded, "personal": round(r["amount"] - ded, 2)})
    return out


def load_phone_rows(year):
    return pct_rows("phone_bills", "bill_month", year)


def phone_totals(rows):
    billed = round(sum(r["amount"] for r in rows), 2)
    ded = round(sum(r["deduction"] for r in rows), 2)
    return {"billed": billed, "deduction": ded, "months": len(rows),
            "avg_pct": round(ded / billed * 100, 1) if billed else 0}


def load_expense_rows(year):
    return [{**r, "category_name": EXPENSE_TYPES.get(r["category"], r["category"].title())}
            for r in pct_rows("expenses", "exp_date", year)]


def expense_totals(rows):
    by_cat = {k: round(sum(r["deduction"] for r in rows if r["category"] == k), 2) for k in EXPENSE_TYPES}
    return {"spent": round(sum(r["amount"] for r in rows), 2), "deduction": round(sum(r["deduction"] for r in rows), 2),
            "count": len(rows), "by_cat": by_cat}


def _iso_date(v):
    return datetime.strptime(v, "%Y-%m-%d").date().isoformat()


def _month(v):
    return datetime.strptime(v, "%Y-%m").strftime("%Y-%m")


def _choice(options):
    def check(v):
        if v not in options:
            raise ValueError
        return v
    return check


def _number(positive=False, optional=False):
    def check(v):
        n = to_float(v)
        if n is None and optional:
            return None
        if n is None and not positive:
            return 0.0
        if n is None or n < 0 or (positive and n == 0):
            raise ValueError
        return n
    return check


def _pct(v):
    n = to_float(v.replace("%", ""))
    if n is None or not 0 <= n <= 100:
        raise ValueError
    return n


def _text(limit=300, required=False):
    def check(v):
        if required and not v:
            raise ValueError
        return v[:limit]
    return check


EDITABLE = {
    "blocks": {"work_date": _iso_date, "platform": _choice(PLATFORMS), "hours": _number(), "gross": _number(),
               "tips": _number(), "miles": _number(), "start_odo": _number(optional=True),
               "end_odo": _number(optional=True), "notes": _text()},
    "trips": {"trip_date": _iso_date, "description": _text(), "miles": _number(positive=True)},
    "phone_bills": {"bill_month": _month, "provider": _text(120), "amount": _number(positive=True),
                    "business_pct": _pct, "notes": _text()},
    "expenses": {"exp_date": _iso_date, "item": _text(120, required=True), "category": _choice(EXPENSE_TYPES),
                 "amount": _number(positive=True), "business_pct": _pct, "notes": _text()},
}


def save_cell(table, row_id, extra_where=""):
    field = request.form.get("field")
    try:
        value = EDITABLE[table][field](request.form.get("value", "").strip())
    except (KeyError, ValueError, TypeError):
        return {"ok": False, "error": "Invalid value"}, 400
    db = get_db()
    if not db.execute(f"UPDATE {table} SET {field}=? WHERE id=? AND user_id=? {extra_where}",
                      (value, row_id, uid())).rowcount:
        return {"ok": False, "error": "Not found"}, 404
    if table == "blocks":
        if field in ("start_odo", "end_odo"):
            r = db.execute("SELECT start_odo, end_odo FROM blocks WHERE id=?", (row_id,)).fetchone()
            if r["start_odo"] is not None and r["end_odo"] is not None and 0 < r["end_odo"] - r["start_odo"] <= 2000:
                db.execute("UPDATE blocks SET miles=? WHERE id=?", (round(r["end_odo"] - r["start_odo"], 1), row_id))
        if field in ("work_date", "platform", "miles", "start_odo", "end_odo"):
            sync_block_trip(row_id)
    db.commit()
    return {"ok": True}


def remove_upload(name):
    if name and owns_upload(name):
        try:
            os.remove(os.path.join(UPLOAD_DIR, name))
        except OSError:
            pass


def remove_unsaved_scans(max_age=86400):
    used = {r[0] for r in get_db().execute("SELECT image FROM blocks WHERE user_id=? AND image<>''", (uid(),))}
    prefix, cutoff = f"u{uid()}_", time.time() - max_age
    for name in os.listdir(UPLOAD_DIR):
        path = os.path.join(UPLOAD_DIR, name)
        if (name.startswith(prefix) and not name.startswith(prefix + "receipt_") and name not in used
                and os.path.getmtime(path) < cutoff):
            try:
                os.remove(path)
            except OSError:
                pass


def sheet_text(v):
    if not isinstance(v, str) or v[:1] not in ("=", "+", "-", "@", "\t", "\r"):
        return v
    try:
        float(v.replace(",", ""))
        return v
    except ValueError:
        return "'" + v


def keep_text(ws, row, cols):
    for c in cols:
        if ws[f"{c}{row}"].data_type == "f":
            ws[f"{c}{row}"].data_type = "s"


def csv_download(filename, header, rows):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows([[sheet_text(v) for v in row] for row in rows])
    return send_file(io.BytesIO(buf.getvalue().encode()), mimetype="text/csv", as_attachment=True, download_name=filename)


@app.route("/")
def dashboard():
    today = date.today()
    year = dashboard_year()
    s_start, s_end = date(year, 1, 1), date(year, 12, 31)
    blocks = block_rows("work_date BETWEEN ? AND ?", (s_start.isoformat(), s_end.isoformat()))

    gross = sum(b["gross"] for b in blocks)
    net = sum(b["net"] for b in blocks)
    enabled = enabled_platforms()
    used = {b["platform"] for b in blocks}
    tile_platforms = [k for k in PLATFORMS if k in enabled or k in used]
    per_platform = []
    for p in tile_platforms:
        bs = [b for b in blocks if b["platform"] == p]
        hrs = sum(b["hours"] for b in bs)
        pnet = sum(b["net"] for b in bs)
        per_platform.append({"key": p, "name": PLATFORM_NAMES[p], "hours": hrs, "net": pnet,
                             "net_hr": (pnet / hrs) if hrs else None})

    trips = trip_rows("trip_date BETWEEN ? AND ? AND category='business'", (s_start.isoformat(), s_end.isoformat()))
    miles = sum(t["miles"] for t in trips)
    deduction = sum(t["amount"] for t in trips)

    week_start = today - timedelta(days=today.weekday())
    week_blocks = block_rows("work_date BETWEEN ? AND ?", (week_start.isoformat(), today.isoformat()))
    weekly_goal = num_setting("weekly_goal")
    work_days = max(num_setting("work_days"), 1)
    week_gross = sum(b["gross"] for b in week_blocks)

    first = today - timedelta(days=13)
    recent = block_rows("work_date BETWEEN ? AND ?", (first.isoformat(), today.isoformat()))
    colours = {p[0]: p[3] for p in PLATFORM_LIST}
    in_chart = [k for k in PLATFORMS if k in enabled or any(b["platform"] == k for b in recent)]
    series = [{"key": k, "name": PLATFORM_NAMES[k]} for k in in_chart if colours[k]]
    grouped = [k for k in in_chart if not colours[k]]
    if grouped:
        series.append({"key": "_other", "name": "Other" if len(grouped) > 1 else PLATFORM_NAMES[grouped[0]]})

    def series_key(platform):
        return platform if colours.get(platform) else "_other"

    days = []
    for i in range(14):
        d = first + timedelta(days=i)
        day = {"date": d.isoformat(), "dow": "MTWTFSS"[d.weekday()], "md": f"{d.month}/{d.day}",
               "label": d.strftime("%a %b ") + str(d.day)}
        for sr in series:
            bs = [b for b in recent if b["work_date"] == day["date"] and series_key(b["platform"]) == sr["key"]]
            day[sr["key"]] = {"gross": round(sum(b["gross"] for b in bs), 2), "net": round(sum(b["net"] for b in bs), 2),
                              "hours": round(sum(b["hours"] for b in bs), 2)}
        days.append(day)

    return render_template(
        "dashboard.html",
        dash_year=year,
        gross=gross, net=net, kept=(net / gross * 100) if gross else 0,
        paid_blocks=sum(1 for b in blocks if b["gross"] > 0),
        per_platform=per_platform, miles=miles, deduction=deduction,
        week={"gross": week_gross, "goal": weekly_goal, "pct": min(week_gross / weekly_goal * 100, 100) if weekly_goal else 0,
              "left": max(weekly_goal - week_gross, 0), "start": week_start},
        pace=round(weekly_goal / work_days, 2) if weekly_goal else 0,
        chart_days=days, chart_series=series,
        latest=block_rows(order="work_date DESC, start_time DESC, id DESC LIMIT 6"),
        timer=get_timer(), timer_on=get_setting("block_timer") == "1", clock=clock,
        platforms=enabled_platforms(), start_platform=default_platform(),
        platform_list_names=PLATFORM_NAMES,
        last_odo=last_end_odo(),
    )


@app.route("/blocks")
def blocks_page():
    year = request.args.get("year", type=int) or date.today().year
    rows = block_rows("substr(work_date,1,4)=?", (str(year),), order="work_date DESC, start_time DESC, id DESC")
    tot = {k: sum(r[k] for r in rows) for k in ("hours", "gross", "miles", "gas", "net")}
    tot["net_hr"] = tot["net"] / tot["hours"] if tot["hours"] else None
    return render_template("blocks.html", rows=rows, tot=tot, year=year, years=years_available(),
                           platforms=enabled_platforms(), all_platforms=PLATFORMS, platform_names=PLATFORM_NAMES,
                           today=date.today().isoformat(),
                           ocr_ready=ocr.ocr_available(), mpg=num_setting("mpg"), gas_price=num_setting("gas_price"),
                           last_odo=last_end_odo(), prefill=timer_prefill())


def get_timer():
    r = get_db().execute("SELECT * FROM timers WHERE user_id=?", (uid(),)).fetchone()
    if not r:
        return None
    t = dict(r)
    start = datetime.fromisoformat(t["started_at"])
    end = datetime.fromisoformat(t["ended_at"]) if t["ended_at"] else datetime.now()
    t.update(start=start, end=end, elapsed=max(int((end - start).total_seconds()), 0),
             platform_name=platform_name(t["platform"]), color=f"var(--p-{t['platform']})",
             long=(end - start) > timedelta(hours=16))
    return t


def clock(dt):
    return dt.strftime("%I:%M %p").lstrip("0")


def default_platform():
    enabled = enabled_platforms()
    r = get_db().execute("SELECT platform FROM blocks WHERE user_id=? ORDER BY work_date DESC, id DESC LIMIT 1",
                         (uid(),)).fetchone()
    return r["platform"] if r and r["platform"] in enabled else enabled[0]


def timer_odo(field):
    v = (request.form.get(field) or "").strip()
    if not v:
        return None
    n = to_float(v)
    if n is None or n < 0:
        raise ValueError
    return n


@app.post("/timer/start")
def timer_start():
    db = get_db()
    if get_setting("block_timer") != "1":
        flash("The block timer is off - turn it on in Settings.")
        return redirect(url_for("dashboard"))
    if db.execute("SELECT 1 FROM timers WHERE user_id=?", (uid(),)).fetchone():
        flash("A block is already going - end or cancel it first.")
        return redirect(url_for("dashboard"))
    platform = request.form.get("platform")
    if platform not in PLATFORMS:
        platform = default_platform()
    try:
        start_odo = timer_odo("start_odo")
    except ValueError:
        flash("Couldn't read that odometer reading.")
        return redirect(url_for("dashboard"))
    db.execute("INSERT INTO timers (user_id, platform, started_at, start_odo) VALUES (?,?,?,?)",
               (uid(), platform, datetime.now().isoformat(timespec="seconds"), start_odo))
    db.commit()
    return redirect(url_for("dashboard"))


@app.post("/timer/end")
def timer_end():
    t = get_timer()
    if not t or t["ended_at"]:
        return redirect(url_for("blocks_page", timer=1) + "#add" if t else url_for("dashboard"))
    try:
        end_odo = timer_odo("end_odo")
    except ValueError:
        flash("Couldn't read that odometer reading.")
        return redirect(url_for("dashboard"))
    if end_odo is not None and t["start_odo"] is not None:
        if end_odo < t["start_odo"]:
            flash("The end odometer reading is lower than the start - check it. The block is still going.")
            return redirect(url_for("dashboard"))
        if end_odo - t["start_odo"] > 2000:
            flash("That's over 2,000 miles from the start reading - check it. The block is still going.")
            return redirect(url_for("dashboard"))
    get_db().execute("UPDATE timers SET ended_at=?, end_odo=? WHERE user_id=?",
                     (datetime.now().isoformat(timespec="seconds"), end_odo, uid()))
    get_db().commit()
    return redirect(url_for("blocks_page", timer=1) + "#add")


@app.post("/timer/cancel")
def timer_cancel():
    get_db().execute("DELETE FROM timers WHERE user_id=?", (uid(),))
    get_db().commit()
    flash("Timer discarded.")
    return redirect(url_for("dashboard"))


def timer_prefill():
    t = get_timer()
    if not t or not t["ended_at"]:
        return None
    start, end = t["start"], t["end"]
    miles = None
    if t["start_odo"] is not None and t["end_odo"] is not None:
        miles = round(t["end_odo"] - t["start_odo"], 1)
    hours = hours_between(start.strftime("%H:%M"), end.strftime("%H:%M")) or 0.0
    return {"work_date": start.date().isoformat(), "platform": t["platform"], "platform_name": t["platform_name"],
            "start_time": start.strftime("%H:%M"), "end_time": end.strftime("%H:%M"),
            "hours": round(hours, 2) if hours else "", "start_odo": t["start_odo"], "end_odo": t["end_odo"],
            "miles": miles, "start_label": clock(start), "end_label": clock(end), "long": t["long"]}


def last_end_odo():
    r = get_db().execute("SELECT end_odo FROM blocks WHERE user_id=? AND end_odo IS NOT NULL "
                         "ORDER BY work_date DESC, end_time DESC, id DESC LIMIT 1", (uid(),)).fetchone()
    return r["end_odo"] if r else None


@app.post("/blocks/scan")
def blocks_scan():
    f = request.files.get("image")
    if not f or not f.filename:
        return jsonify(ok=False, error="Choose a screenshot first."), 400
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in IMAGE_EXTS:
        return jsonify(ok=False, error="That doesn't look like an image file."), 400
    remove_unsaved_scans()
    name = f"u{uid()}_{date.today().isoformat()}_{uuid.uuid4().hex[:10]}{ext}"
    path = os.path.join(UPLOAD_DIR, name)
    f.save(path)
    try:
        text, fields = ocr.read_image(path)
        if fields.get("platform") and fields["platform"] not in enabled_platforms():
            fields["platform_off"] = PLATFORM_FULL.get(fields["platform"], fields["platform"])
            fields.pop("platform")
            fields["found"] = [x for x in fields["found"] if x != "platform"]
    except RuntimeError as e:
        return jsonify(ok=False, image=name, error=str(e))
    except Exception:
        return jsonify(ok=False, image=name, error="Couldn't read that image - try a regular screenshot (PNG or JPG).")
    return jsonify(ok=True, image=name, fields=fields, text=text)


@app.post("/blocks/add")
def blocks_add():
    f = request.form
    work_date = parse_date(f.get("work_date"), None)
    if work_date is None:
        flash("Pick the date of the block.")
        return redirect(url_for("blocks_page"))
    try:
        gross = to_float(f.get("gross")) or 0.0
        tips = to_float(f.get("tips")) or 0.0
        miles = to_float(f.get("miles")) or 0.0
        hours = to_float(f.get("hours"))
        start_odo, end_odo = to_float(f.get("start_odo")), to_float(f.get("end_odo"))
    except ValueError:
        flash("Couldn't read one of the numbers - check pay, hours, miles and odometer.")
        return redirect(url_for("blocks_page"))
    if start_odo is not None and end_odo is not None:
        if end_odo < start_odo:
            flash("The end odometer reading is lower than the start - check them.")
            return redirect(url_for("blocks_page"))
        if end_odo - start_odo > 2000:
            flash("That's over 2,000 miles between the odometer readings - check them.")
            return redirect(url_for("blocks_page"))
        if not miles:
            miles = end_odo - start_odo
    start, end = (f.get("start_time") or "").strip(), (f.get("end_time") or "").strip()
    if not hours:
        hours = hours_between(start, end) or 0.0
    if gross <= 0 and hours <= 0:
        flash("Enter at least the pay or the hours for the block.")
        return redirect(url_for("blocks_page"))
    platform = f.get("platform") if f.get("platform") in PLATFORMS else enabled_platforms()[0]
    image = os.path.basename(f.get("image") or "")
    if image and (not owns_upload(image) or not os.path.exists(os.path.join(UPLOAD_DIR, image))):
        image = ""

    db = get_db()
    cur = db.execute(
        "INSERT INTO blocks (work_date, platform, start_time, end_time, hours, gross, tips, miles, start_odo, end_odo, "
        "image, notes, user_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (work_date.isoformat(), platform, start, end, round(hours, 2), round(gross, 2), round(tips, 2),
         round(miles, 1), start_odo, end_odo, image, (f.get("notes") or "").strip(), uid()))
    sync_block_trip(cur.lastrowid)
    if f.get("from_timer"):
        db.execute("DELETE FROM timers WHERE user_id=? AND ended_at IS NOT NULL", (uid(),))
    db.commit()
    flash(f"Saved {PLATFORM_NAMES[platform]} block for {work_date.strftime('%b')} {work_date.day}"
          + (f" - {miles:g} mi added to your mileage log." if miles else "."))
    return redirect(url_for("blocks_page", year=work_date.year))


@app.post("/blocks/update/<int:block_id>")
def blocks_update(block_id):
    return save_cell("blocks", block_id)


@app.post("/blocks/delete/<int:block_id>")
def blocks_delete(block_id):
    year = request.args.get("year", type=int)
    db = get_db()
    row = db.execute("SELECT image FROM blocks WHERE id=? AND user_id=?", (block_id, uid())).fetchone()
    if row:
        db.execute("DELETE FROM blocks WHERE id=? AND user_id=?", (block_id, uid()))
        db.execute("DELETE FROM trips WHERE block_id=? AND user_id=?", (block_id, uid()))
        db.commit()
        remove_upload(row["image"])
    return redirect(url_for("blocks_page", year=year))


def owns_upload(name):
    return os.path.basename(name) == name and name.startswith(f"u{uid()}_")


@app.route("/uploads/<path:name>")
def uploaded(name):
    if not owns_upload(name):
        abort(404)
    return send_from_directory(UPLOAD_DIR, name)


@app.route("/blocks/export/<int:year>.csv")
def blocks_export_csv(year):
    def blank(v):
        return "" if v is None else v
    return csv_download(f"blocks_{year}.csv",
                        ["Date", "Platform", "Start", "End", "Hours", "Gross ($)", "Tips ($)", "Start odometer",
                         "End odometer", "Miles", "Gas est ($)", "Net ($)", "Net/hr ($)", "Notes"],
                        [[r["work_date"], r["platform_name"], r["start_time"], r["end_time"], r["hours"], f'{r["gross"]:.2f}',
                          f'{r["tips"]:.2f}', blank(r["start_odo"]), blank(r["end_odo"]), r["miles"], f'{r["gas"]:.2f}',
                          f'{r["net"]:.2f}', "" if r["net_hr"] is None else f'{r["net_hr"]:.2f}', r["notes"]]
                         for r in block_rows("substr(work_date,1,4)=?", (str(year),))])


def deduction_data(year):
    m_rows, p_rows, e_rows = load_rows(year), load_phone_rows(year), load_expense_rows(year)
    kind_order = {"mileage": 0, "expense": 1, "phone": 2}
    ledger = ([{"kind": "mileage", "sort": r["trip_date"], "row": r} for r in m_rows]
              + [{"kind": "expense", "sort": r["exp_date"], "row": r} for r in e_rows]
              + [{"kind": "phone", "sort": r["bill_month"] + "-01", "row": r} for r in p_rows])
    ledger.sort(key=lambda e: (e["sort"], kind_order[e["kind"]], e["row"]["id"]))
    return m_rows, p_rows, e_rows, ledger


@app.route("/deductions")
def deductions():
    year = request.args.get("year", type=int) or date.today().year
    m_rows, p_rows, e_rows, ledger = deduction_data(year)
    total = summarize(m_rows)[1]
    ptot, etot = phone_totals(p_rows), expense_totals(e_rows)
    rates = rate_table()
    block_trips = [r for r in m_rows if r["block_id"]]
    other_trips = [r for r in m_rows if not r["block_id"]]
    return render_template(
        "deductions.html", year=year, years=years_available(), today=date.today().isoformat(),
        ledger=ledger, total=total, totals=ptot, etot=etot, expense_types=EXPENSE_TYPES,
        counts={"mileage": len(m_rows), "expense": len(e_rows), "phone": len(p_rows)},
        block_trips=len(block_trips), block_miles=sum(r["miles"] for r in block_trips),
        other_trips=len(other_trips), other_miles=sum(r["miles"] for r in other_trips),
        business_rate=rate_for(rates, year, "business")[0], rates_exact=year in rates,
        default_pct=get_setting("phone_pct"), default_provider=get_setting("phone_provider"),
        this_month=date.today().strftime("%Y-%m"),
        grand_total=round(total["amount"] + ptot["deduction"] + etot["deduction"], 2),
    )


def to_deductions(year=None, section="mileage"):
    return redirect(url_for("deductions", year=year, _anchor=section))


@app.post("/add")
def add_trip():
    f = request.form
    try:
        trip_date = datetime.strptime(f.get("trip_date") or date.today().isoformat(), "%Y-%m-%d").date()
        start_odo, end_odo = to_float(f.get("start_odo")), to_float(f.get("end_odo"))
        miles = to_float(f.get("miles"))
        if miles is None and start_odo is not None and end_odo is not None:
            miles = end_odo - start_odo
        if miles is None or miles <= 0:
            raise ValueError("Enter miles, or a start and end odometer reading.")
        category = f.get("category") if f.get("category") in CATEGORIES else "business"
    except ValueError as e:
        flash(str(e) if "Enter" in str(e) else "Couldn't read that entry - check the numbers and date.")
        return to_deductions(None, "mileage")
    get_db().execute(
        "INSERT INTO trips (trip_date, description, category, start_odo, end_odo, miles, user_id) VALUES (?,?,?,?,?,?,?)",
        (trip_date.isoformat(), (f.get("description") or "").strip(), category, start_odo, end_odo, round(miles, 1), uid()))
    get_db().commit()
    return to_deductions(trip_date.year, "mileage")


@app.post("/update/<int:trip_id>")
def update_trip(trip_id):
    return save_cell("trips", trip_id, "AND block_id IS NULL")


@app.post("/delete/<int:trip_id>")
def delete_trip(trip_id):
    year = request.args.get("year", type=int)
    get_db().execute("DELETE FROM trips WHERE id=? AND user_id=? AND block_id IS NULL", (trip_id, uid()))
    get_db().commit()
    return to_deductions(year, "entries")


@app.post("/phone/add")
def phone_add():
    f = request.form
    try:
        month = datetime.strptime(f.get("bill_month", ""), "%Y-%m")
        amount = to_float(f.get("amount"))
        pct = to_float(f.get("business_pct"))
        if amount is None or amount <= 0:
            raise ValueError("Enter the bill amount.")
        if pct is None or not 0 <= pct <= 100:
            raise ValueError("Business use % must be between 0 and 100.")
    except ValueError as e:
        msg = str(e)
        flash(msg if ("Enter" in msg or "%" in msg) else "Couldn't read that entry - check the month and numbers.")
        return to_deductions(None, "phone")
    provider = (f.get("provider") or "").strip()
    notes = (f.get("notes") or "").strip()
    months = range(month.month, 13) if f.get("repeat") else [month.month]
    db = get_db()
    for m in months:
        db.execute("INSERT INTO phone_bills (bill_month, provider, amount, business_pct, notes, user_id) VALUES (?,?,?,?,?,?)",
                   (f"{month.year}-{m:02d}", provider, round(amount, 2), pct, notes, uid()))
    set_setting("phone_pct", f"{pct:g}")
    set_setting("phone_provider", provider)
    db.commit()
    if len(months) > 1:
        flash(f"Added {len(months)} months of bills.")
    return to_deductions(month.year, "phone")


@app.post("/phone/update/<int:bill_id>")
def phone_update(bill_id):
    return save_cell("phone_bills", bill_id)


@app.post("/phone/delete/<int:bill_id>")
def phone_delete(bill_id):
    year = request.args.get("year", type=int)
    get_db().execute("DELETE FROM phone_bills WHERE id=? AND user_id=?", (bill_id, uid()))
    get_db().commit()
    return to_deductions(year, "phone")


def _save_receipt(f):
    if not f or not f.filename:
        return ""
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in IMAGE_EXTS | {".pdf"}:
        return ""
    name = f"u{uid()}_receipt_{date.today().isoformat()}_{uuid.uuid4().hex[:10]}{ext}"
    f.save(os.path.join(UPLOAD_DIR, name))
    return name


@app.post("/expenses/add")
def expense_add():
    f = request.form
    exp_date = parse_date(f.get("exp_date"))
    try:
        amount = to_float(f.get("amount"))
        pct = to_float(f.get("business_pct"))
    except ValueError:
        amount = pct = None
    pct = 100.0 if pct is None else pct
    item = (f.get("item") or "").strip()[:120]
    if exp_date is None:
        flash("Pick the date you bought it.")
    elif not item:
        flash("Say what you bought (e.g. flashlight, storage bin).")
    elif amount is None or amount <= 0:
        flash("Enter what it cost.")
    elif not 0 <= pct <= 100:
        flash("Business use % must be between 0 and 100.")
    else:
        category = f.get("category") if f.get("category") in EXPENSE_TYPES else "supplies"
        get_db().execute("INSERT INTO expenses (user_id, exp_date, item, category, amount, business_pct, receipt, notes) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         (uid(), exp_date.isoformat(), item, category, round(amount, 2), pct,
                          _save_receipt(request.files.get("receipt")), (f.get("notes") or "").strip()[:300]))
        get_db().commit()
        return to_deductions(exp_date.year, "expenses")
    return to_deductions(None, "expenses")


@app.post("/expenses/update/<int:exp_id>")
def expense_update(exp_id):
    return save_cell("expenses", exp_id)


@app.post("/expenses/receipt/<int:exp_id>")
def expense_receipt(exp_id):
    db = get_db()
    row = db.execute("SELECT receipt, exp_date FROM expenses WHERE id=? AND user_id=?", (exp_id, uid())).fetchone()
    if row:
        name = _save_receipt(request.files.get("receipt"))
        if name:
            remove_upload(row["receipt"])
            db.execute("UPDATE expenses SET receipt=? WHERE id=? AND user_id=?", (name, exp_id, uid()))
            db.commit()
            flash("Receipt saved.")
        else:
            flash("That file isn't a photo or PDF.")
    return to_deductions(int(row["exp_date"][:4]) if row else None, "expenses")


@app.post("/expenses/delete/<int:exp_id>")
def expense_delete(exp_id):
    db = get_db()
    row = db.execute("SELECT receipt FROM expenses WHERE id=? AND user_id=?", (exp_id, uid())).fetchone()
    if row:
        db.execute("DELETE FROM expenses WHERE id=? AND user_id=?", (exp_id, uid()))
        db.commit()
        remove_upload(row["receipt"])
    return to_deductions(request.args.get("year", type=int), "expenses")


def _delete_user_data(db, user_id):
    for t in ("trips", "blocks", "phone_bills", "expenses", "user_settings", "reset_codes", "timers"):
        db.execute(f"DELETE FROM {t} WHERE user_id=?", (user_id,))
    db.execute("DELETE FROM users WHERE id=?", (user_id,))
    for name in os.listdir(UPLOAD_DIR):
        if name.startswith(f"u{user_id}_"):
            try:
                os.remove(os.path.join(UPLOAD_DIR, name))
            except OSError:
                pass


def _admin_count(db):
    return db.execute("SELECT COUNT(*) FROM users WHERE is_admin=1").fetchone()[0]


def _temp_password():
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(3))


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    db = get_db()
    me = g.user
    if request.method == "POST":
        form = request.form.get("form")
        anchor = None
        if form == "general":
            anchor = "earnings"
            errors = []
            for key in ("mpg", "gas_price", "weekly_goal", "work_days"):
                try:
                    v = to_float(request.form.get(key))
                    if v is None or v < 0 or (key in ("mpg", "work_days") and v == 0):
                        raise ValueError
                    if key == "work_days" and v > 7:
                        raise ValueError
                    set_setting(key, f"{v:g}")
                except ValueError:
                    errors.append(key.replace("_", " "))
            db.commit()
            flash("Settings saved." if not errors else f"Saved, except: {', '.join(errors)} (check those values).")
        elif form == "dashboard":
            anchor = "dashboard"
            set_setting("block_timer", "1" if request.form.get("block_timer") else "0")
            dy = request.form.get("dashboard_year", "current")
            if dy == "current" or (dy.isdigit() and 2000 <= int(dy) <= 2100):
                set_setting("dashboard_year", dy)
                db.commit()
                flash("Dashboard settings saved.")
            else:
                db.commit()
                flash("Saved, except the dashboard year (pick one from the list).")
        elif form == "platforms":
            anchor = "apps"
            chosen = [k for k in PLATFORMS if request.form.get(f"p_{k}")]
            if chosen:
                set_setting("platforms", ",".join(chosen))
                db.commit()
                flash(f"Showing {len(chosen)} app{'s' if len(chosen) != 1 else ''} in the drop-downs.")
            else:
                flash("Pick at least one app.")
        elif form == "account":
            anchor = "account"
            name, email, pw, pw2 = account_form()
            error = ("Current password is wrong - nothing changed."
                     if not check_password_hash(me["pw_hash"], request.form.get("current") or "")
                     else account_error(name, email, pw, pw2, me["id"], need_pw=bool(me["must_change"])))
            if error:
                flash(error)
            else:
                db.execute("UPDATE users SET username=?, email=? WHERE id=?", (name, email, me["id"]))
                if pw:
                    db.execute("UPDATE users SET pw_hash=?, must_change=0, auth_version=auth_version+1 WHERE id=?",
                               (generate_password_hash(pw), me["id"]))
                db.commit()
                if pw:
                    login_session(get_user(me["id"]))
                    session.permanent = True
                flash("Account updated." + (" Other devices will need to sign in again." if pw else ""))
        elif form == "delete_me":
            anchor = "account"
            if not check_password_hash(me["pw_hash"], request.form.get("current") or ""):
                flash("Password is wrong - your account was not deleted.")
            elif me["is_admin"] and _admin_count(db) == 1 and db.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 1:
                flash("You're the only admin. Make someone else an admin first.")
            else:
                _delete_user_data(db, me["id"])
                db.commit()
                session.clear()
                return redirect(url_for("login") if any_users() else url_for("setup"))
        elif form and form.startswith(("invite_", "user_", "smtp", "rates")):
            admin_only()
            anchor = "users"
            if form == "invite_new":
                token = secrets.token_urlsafe(18)
                expires = (datetime.now() + timedelta(days=INVITE_DAYS)).isoformat(timespec="seconds")
                db.execute("INSERT INTO invites (token, created_by, created_at, expires_at, note) VALUES (?,?,?,?,?)",
                           (token, me["id"], _now(), expires, (request.form.get("note") or "").strip()[:60]))
                db.commit()
                flash("Invite link created - copy it below and send it to them.")
            elif form == "invite_revoke":
                db.execute("DELETE FROM invites WHERE token=? AND used_by IS NULL", (request.form.get("token"),))
                db.commit()
                flash("Invite link cancelled.")
            elif form.startswith("user_"):
                target = get_user(request.form.get("user_id", type=int))
                if target is None:
                    flash("That user doesn't exist any more.")
                elif form == "user_reset":
                    temp = _temp_password()
                    note = (f"Your password was reset by {me['username']} on "
                            f"{datetime.now().strftime('%b %d, %Y at %I:%M %p').replace(' 0', ' ')}.")
                    db.execute("UPDATE users SET pw_hash=?, must_change=1, auth_version=auth_version+1, notice=? WHERE id=?",
                               (generate_password_hash(temp), note, target["id"]))
                    db.commit()
                    if target["email"] and smtp_ready():
                        try:
                            send_email(target["email"], "Your Gigonomics password was reset",
                                       f"Hi {target['username']},\n\n{note}\nYou'll be asked to choose a new password "
                                       f"the next time you sign in.\n")
                        except Exception:
                            app.logger.exception("Couldn't send reset notice")
                    flash(f"Temporary password for {target['username']}: {temp}  - send it to them. "
                          f"They'll have to choose a new one when they sign in, and they'll see that you reset it.")
                elif form == "user_email_code":
                    if target["email"] and smtp_ready():
                        try:
                            send_reset_code(target)
                            flash(f"Sent a reset code to {target['username']}'s email.")
                        except Exception as e:
                            flash(f"Couldn't send the email: {e}")
                    else:
                        flash("They don't have an email address, or email isn't set up.")
                elif form == "user_admin":
                    make = request.form.get("make") == "1"
                    if not make and target["is_admin"] and _admin_count(db) == 1:
                        flash("There has to be at least one admin.")
                    else:
                        db.execute("UPDATE users SET is_admin=? WHERE id=?", (1 if make else 0, target["id"]))
                        db.commit()
                        flash(f"{target['username']} is {'now an admin' if make else 'no longer an admin'}.")
                elif form == "user_delete":
                    if target["id"] == me["id"]:
                        flash("To delete your own account, use the Account section.")
                    elif (request.form.get("confirm") or "").strip().lower() != target["username"].lower():
                        flash(f"Type {target['username']} to confirm deleting their account.")
                    else:
                        _delete_user_data(db, target["id"])
                        db.commit()
                        flash(f"Deleted {target['username']} and all of their data.")
            elif form == "smtp":
                anchor = "email"
                f = request.form
                set_server_setting("smtp_host", (f.get("smtp_host") or "").strip())
                set_server_setting("smtp_port", (f.get("smtp_port") or "587").strip())
                set_server_setting("smtp_security", f.get("smtp_security") if f.get("smtp_security") in ("starttls", "ssl", "none") else "starttls")
                set_server_setting("smtp_user", (f.get("smtp_user") or "").strip())
                if f.get("smtp_password"):
                    set_server_setting("smtp_password", f.get("smtp_password"))
                set_server_setting("smtp_from", (f.get("smtp_from") or "").strip())
                db.commit()
                flash("Email settings saved. Use Send test email to check them.")
            elif form == "smtp_test":
                anchor = "email"
                if not me["email"]:
                    flash("Add your own email address in the Account section first.")
                elif not smtp_ready():
                    flash("Fill in the email settings first.")
                else:
                    try:
                        send_email(me["email"], "Gigonomics test email",
                                   "It works! Gigonomics can send password reset codes.\n")
                        flash(f"Test email sent to {me['email']}.")
                    except Exception as e:
                        flash(f"Couldn't send: {e}")
            elif form == "rates":
                anchor = "rates"
                try:
                    year = int(request.form["year"])
                    if not 2000 <= year <= 2100:
                        raise ValueError
                    for c in CATEGORIES:
                        val = to_float(request.form.get(c))
                        if val is not None:
                            if val > 5:
                                val = val / 100
                            if not 0 <= val <= 5:
                                raise ValueError
                            db.execute("INSERT OR REPLACE INTO rates (year, category, rate) VALUES (?,?,?)", (year, c, val))
                    db.commit()
                    flash(f"Saved IRS rates for {year}.")
                except (ValueError, KeyError):
                    flash("Couldn't save those rates - check the year and numbers.")
        return redirect(url_for("settings_page", _anchor=anchor) if anchor else url_for("settings_page"))

    ctx = {}
    if me["is_admin"]:
        users = db.execute("SELECT id, username, email, is_admin, created_at, last_login, must_change FROM users "
                           "ORDER BY username COLLATE NOCASE").fetchall()
        invites = db.execute("SELECT i.*, u.username AS used_name FROM invites i LEFT JOIN users u ON u.id=i.used_by "
                             "ORDER BY i.created_at DESC LIMIT 20").fetchall()
        ctx = {"users": users, "invites": invites, "now_iso": _now(),
               "smtp": {k: server_setting(k) for k in SERVER_SETTINGS if k != "smtp_password"},
               "smtp_has_pw": bool(server_setting("smtp_password")), "smtp_ready": smtp_ready()}
    return render_template(
        "settings.html", rates=rate_table(), categories=CATEGORIES, next_year=date.today().year + 1,
        s={k: get_setting(k) for k in ("mpg", "gas_price", "weekly_goal", "work_days")},
        dashboard_year=get_setting("dashboard_year"), years=years_available(), this_year=date.today().year,
        block_timer=get_setting("block_timer") == "1",
        enabled=enabled_platforms(), platform_full=PLATFORM_FULL, ocr_ready=ocr.ocr_available(),
        can_email=smtp_ready(), **ctx)


@app.post("/settings/theme")
def set_theme():
    theme = request.form.get("theme")
    if theme in THEMES:
        set_setting("theme", theme)
        get_db().commit()
    if request.headers.get("X-Requested-With") == "fetch":
        return {"ok": theme in THEMES}
    return redirect(url_for("settings_page"))


def deductions_csv(year):
    out = []
    for e in deduction_data(year)[3]:
        r = e["row"]
        if e["kind"] == "mileage":
            out.append([r["trip_date"], "Block miles" if r["block_id"] else "Other miles", r["description"],
                         f'{r["miles"]:g} mi', f'${r["rate"]:.3f}/mi', f'{r["amount"]:.2f}', "", ""])
        elif e["kind"] == "expense":
            out.append([r["exp_date"], r["category_name"], r["item"], f'{r["amount"]:.2f}', f'{r["business_pct"]:g}%',
                        f'{r["deduction"]:.2f}', "yes" if r["receipt"] else "", r["notes"]])
        else:
            out.append([r["bill_month"], "Phone bill", r["provider"], f'{r["amount"]:.2f}', f'{r["business_pct"]:g}%',
                        f'{r["deduction"]:.2f}', "", r["notes"]])
    out.append(["TOTAL", "", "", "", "", f'{sum(float(x[5]) for x in out):.2f}', "", ""])
    return csv_download(f"deductions_{year}.csv",
                        ["Date", "Type", "Description", "Amount", "Rate / %", "Deductible ($)", "Receipt", "Notes"], out)


MONEY_FMT = "$#,##0.00"


def new_sheet(wb, title, headers, widths):
    from openpyxl.styles import Alignment, Font, PatternFill
    ws = wb.create_sheet(title)
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="217346")
        cell.alignment = Alignment(horizontal="center")
    for i, width in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = width
    ws.freeze_panes = "A2"
    return ws


def total_row(ws, n_rows, sum_cols, money_cols):
    from openpyxl.styles import Font
    last, t = n_rows + 1, n_rows + 2
    ws[f"A{t}"] = "TOTAL"
    ws[f"A{t}"].font = Font(bold=True)
    for c in sum_cols:
        ws[f"{c}{t}"] = f"=SUM({c}2:{c}{last})" if n_rows else 0
        ws[f"{c}{t}"].font = Font(bold=True)
        if c in money_cols:
            ws[f"{c}{t}"].number_format = MONEY_FMT


def trip_type(r):
    kind = "Block miles" if r["block_id"] else "Other miles"
    return kind if r["category"] == "business" else f"{kind} ({r['category']})"


def as_date(iso):
    return datetime.strptime(iso, "%Y-%m-%d").date()


@app.route("/export/<int:year>.<fmt>")
def export(year, fmt):
    if fmt == "csv":
        return deductions_csv(year)
    if fmt != "xlsx":
        abort(404)
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    rows = load_rows(year)
    total = summarize(rows)[1]
    ws = new_sheet(wb, f"Mileage {year}", ["Date", "Description", "Type", "Start Odometer", "End Odometer", "Miles",
                                           "IRS Rate ($/mi)", "Deduction ($)"], (12, 40, 12, 15, 15, 10, 15, 15))
    for i, r in enumerate(rows, start=2):
        ws.append([as_date(r["trip_date"]), r["description"], trip_type(r), r["start_odo"], r["end_odo"], r["miles"],
                   r["rate"], f"=ROUND(F{i}*G{i},2)"])
        keep_text(ws, i, "B")
        ws[f"A{i}"].number_format = "yyyy-mm-dd"
        ws[f"G{i}"].number_format = "$0.000"
        ws[f"H{i}"].number_format = MONEY_FMT
    total_row(ws, len(rows), "FH", "H")

    brows = block_rows("substr(work_date,1,4)=?", (str(year),))
    ws = new_sheet(wb, f"Blocks {year}", ["Date", "Platform", "Start", "End", "Hours", "Gross ($)", "Tips ($)", "Miles",
                                          "Gas est ($)", "Net ($)", "Notes"], (12, 10, 8, 8, 8, 11, 10, 8, 11, 11, 30))
    for i, r in enumerate(brows, start=2):
        ws.append([as_date(r["work_date"]), r["platform_name"], r["start_time"], r["end_time"], r["hours"], r["gross"],
                   r["tips"], r["miles"], r["gas"], r["net"], r["notes"]])
        keep_text(ws, i, "K")
        ws[f"A{i}"].number_format = "yyyy-mm-dd"
        for c in "FGIJ":
            ws[f"{c}{i}"].number_format = MONEY_FMT
    total_row(ws, len(brows), "EFGHIJ", "FGIJ")

    prows = load_phone_rows(year)
    ws = new_sheet(wb, f"Phone {year}", ["Month", "Provider", "Total Bill ($)", "Business Use %", "Deductible ($)",
                                         "Personal ($)", "Notes"], (10, 22, 14, 15, 15, 14, 36))
    for i, r in enumerate(prows, start=2):
        ws.append([r["bill_month"], r["provider"], r["amount"], r["business_pct"] / 100, f"=ROUND(C{i}*D{i},2)",
                   f"=C{i}-E{i}", r["notes"]])
        keep_text(ws, i, "BG")
        ws[f"D{i}"].number_format = "0%"
        for c in "CEF":
            ws[f"{c}{i}"].number_format = MONEY_FMT
    total_row(ws, len(prows), "CEF", "CEF")

    erows = load_expense_rows(year)
    ws = new_sheet(wb, f"Expenses {year}", ["Date", "Item", "Category", "Cost ($)", "Business Use %", "Deductible ($)",
                                            "Receipt", "Notes"], (12, 30, 20, 11, 15, 14, 9, 30))
    for i, r in enumerate(erows, start=2):
        ws.append([as_date(r["exp_date"]), r["item"], r["category_name"], r["amount"], r["business_pct"] / 100,
                   f"=ROUND(D{i}*E{i},2)", "yes" if r["receipt"] else "", r["notes"]])
        keep_text(ws, i, "BH")
        ws[f"A{i}"].number_format = "yyyy-mm-dd"
        ws[f"E{i}"].number_format = "0%"
        for c in "DF":
            ws[f"{c}{i}"].number_format = MONEY_FMT
    total_row(ws, len(erows), "DF", "DF")

    ws = new_sheet(wb, f"All deductions {year}", ["Date", "Type", "Description", "Miles", "IRS Rate ($/mi)", "Cost ($)",
                                                   "Business Use %", "Deductible ($)", "Receipt", "Notes"],
                   (12, 22, 36, 9, 15, 11, 15, 15, 9, 36))
    ledger = deduction_data(year)[3]
    for i, e in enumerate(ledger, start=2):
        r = e["row"]
        if e["kind"] == "mileage":
            ws.append([as_date(r["trip_date"]), trip_type(r), r["description"],
                       r["miles"], r["rate"], None, None, f"=ROUND(D{i}*E{i},2)", "", ""])
        elif e["kind"] == "expense":
            ws.append([as_date(r["exp_date"]), r["category_name"], r["item"], None, None, r["amount"],
                       r["business_pct"] / 100, f"=ROUND(F{i}*G{i},2)", "yes" if r["receipt"] else "", r["notes"]])
        else:
            ws.append([r["bill_month"], "Phone bill", r["provider"], None, None, r["amount"],
                       r["business_pct"] / 100, f"=ROUND(F{i}*G{i},2)", "", r["notes"]])
        keep_text(ws, i, "CJ")
        if e["kind"] != "phone":
            ws[f"A{i}"].number_format = "yyyy-mm-dd"
        ws[f"E{i}"].number_format = "$0.000"
        ws[f"G{i}"].number_format = "0%"
        for c in "FH":
            ws[f"{c}{i}"].number_format = MONEY_FMT
    total_row(ws, len(ledger), "DFH", "FH")
    wb.move_sheet(ws, offset=-len(wb.sheetnames) + 1)

    ptot, etot = phone_totals(prows), expense_totals(erows)
    s = wb.create_sheet("Summary", 1)
    s.append(["Mileage", "Trips", "Miles", "Deduction ($)"])
    for cell in s[1]:
        cell.font = Font(bold=True)
    groups = {}
    for r in rows:
        g = groups.setdefault(trip_type(r), [0, 0.0, 0.0])
        g[0] += 1
        g[1] += r["miles"]
        g[2] += r["amount"]
    for name in sorted(groups, key=lambda n: (not n.startswith("Block"), n)):
        n, miles, amount = groups[name]
        s.append([name, n, round(miles, 1), round(amount, 2)])
    s.append(["Mileage total", total["trips"], round(total["miles"], 1), total["amount"]])
    s.append([])
    s.append(["Phone (business portion)", ptot["months"], None, ptot["deduction"]])
    for k, name in EXPENSE_TYPES.items():
        if etot["by_cat"][k]:
            s.append([name, sum(1 for r in erows if r["category"] == k), None, etot["by_cat"][k]])
    s.append([])
    s.append([f"{year} TOTAL DEDUCTIONS", None, None, round(total["amount"] + ptot["deduction"] + etot["deduction"], 2)])
    s.append([])
    s.append(["Earnings (blocks)", len(brows), None, None])
    s.append(["Gross pay", None, None, round(sum(r["gross"] for r in brows), 2)])
    s.append(["Net after gas estimate", None, None, round(sum(r["net"] for r in brows), 2)])
    for row in s.iter_rows(min_row=2):
        row[3].number_format = MONEY_FMT
        if "total" in str(row[0].value or "").lower():
            for cell in row:
                cell.font = Font(bold=True)
    for col, width in zip("ABCD", (28, 8, 12, 15)):
        s.column_dimensions[col].width = width

    wb.active = 0
    out = io.BytesIO()
    wb.save(out)
    out.seek(0)
    return send_file(out, as_attachment=True, download_name=f"gigonomics_{year}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


init_db()

if __name__ == "__main__" and len(sys.argv) > 1:
    db = sqlite3.connect(DB_PATH)
    db.row_factory = sqlite3.Row
    cmd = sys.argv[1]
    if cmd == "list-users":
        for r in db.execute("SELECT username, email, is_admin, last_login FROM users ORDER BY username"):
            print(f"{r['username']:20s} {'admin ' if r['is_admin'] else '      '} {r['email'] or '-':30s} last sign-in: {r['last_login'] or 'never'}")
    elif cmd == "reset-password" and len(sys.argv) == 3:
        r = db.execute("SELECT id, username FROM users WHERE username=? COLLATE NOCASE", (sys.argv[2],)).fetchone()
        if not r:
            sys.exit(f"No user called {sys.argv[2]!r}. Try: python app.py list-users")
        temp = _temp_password()
        db.execute("UPDATE users SET pw_hash=?, must_change=1, auth_version=auth_version+1, notice=? WHERE id=?",
                   (generate_password_hash(temp), f"Your password was reset from the server on {date.today():%b %d, %Y}.", r["id"]))
        db.commit()
        print(f"Temporary password for {r['username']}: {temp}\n(They'll choose a new one when they sign in.)")
    else:
        sys.exit("Commands: list-users | reset-password <username>")
    sys.exit(0)

if __name__ == "__main__":
    print(f"Gigonomics running at http://localhost:{PORT}  (data: {DATA_DIR})")
    if not ocr.ocr_available():
        print("Note: Tesseract OCR not found - screenshot reading is off until it's installed (see README).")
    app.run(host="0.0.0.0", port=PORT, debug=os.environ.get("FLASK_DEBUG") == "1")
