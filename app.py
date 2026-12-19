"""IAA IT Attendance System
Created by: Next Level | Developer: basatkwilola@gmail.com
Run:  pip install -r requirements.txt  &&  python app.py   ->  http://localhost:5000
Works as a website AND as an installable app (PWA: "Add to Home screen / Install").
"""
import csv, io, os, secrets, smtplib, sqlite3
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from functools import wraps

from flask import (Flask, Response, abort, flash, g, redirect, render_template,
                   request, session, url_for)
from jinja2 import DictLoader
from markupsafe import Markup
from werkzeug.security import check_password_hash, generate_password_hash

ADMIN_EMAIL = "basatkwilola@gmail.com"
COURSE = "Information Technology (IT)"
DB = os.environ.get("DB_PATH", "iaa_attendance.db")
EAT = timezone(timedelta(hours=3))  # Tanzania time

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(16)

# ---------------------------------------------------------------- templates
BASE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>IAA IT Attendance</title><link rel="manifest" href="/manifest.json">
<meta name="theme-color" content="#0f766e"><link rel="icon" href="/icon.svg">
<style>
:root{--bg:#f4f6f5;--card:#fff;--tx:#14211e;--mu:#5d6f6a;--pr:#0f766e;--on:#fff;--bd:#dde5e2}
@media(prefers-color-scheme:dark){:root{--bg:#0e1514;--card:#16201e;--tx:#e8f0ee;--mu:#9bb0aa;--pr:#2dd4bf;--on:#04211d;--bd:#26332f}}
*{box-sizing:border-box}body{margin:0;font:16px/1.5 system-ui,sans-serif;background:var(--bg);color:var(--tx)}
header{display:flex;justify-content:space-between;align-items:center;padding:12px 20px;background:var(--card);border-bottom:1px solid var(--bd)}
a{color:var(--pr)}main{max-width:960px;margin:20px auto;padding:0 16px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:18px;margin-bottom:16px}
input,select{width:100%;padding:10px;margin:4px 0 12px;border:1px solid var(--bd);border-radius:8px;background:var(--bg);color:var(--tx);font:inherit}
button,.btn{background:var(--pr);color:var(--on);border:0;border-radius:8px;padding:10px 16px;font:inherit;cursor:pointer;text-decoration:none;display:inline-block}
.msg{background:#fff7d6;color:#5c4a00;padding:10px 14px;border-radius:8px;margin-bottom:12px}
.tbl{overflow-x:auto}table{width:100%;border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid var(--bd);text-align:left;white-space:nowrap}
.Present{color:#15803d}.Late{color:#b45309}.Absent{color:#dc2626}.mu{color:var(--mu);font-size:14px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.row input{width:auto;margin:0}
footer{text-align:center;padding:20px;color:var(--mu);font-size:13px}
</style></head><body>
<header><div><b style="color:var(--pr)">IAA</b> IT Attendance</div>
<div class="row">{% if user %}<span class="mu">{{ user.name }}</span><a href="{{ url_for('logout') }}">Sign out</a>{% endif %}</div></header>
<main>{% for m in get_flashed_messages() %}<div class="msg">{{ m }}</div>{% endfor %}{% block body %}{% endblock %}</main>
<footer>Institute of Accountancy Arusha (IAA) &middot; {{ course }}<br>
Created by <b>Next Level</b> &middot; Developer: <a href="mailto:basatkwilola@gmail.com">basatkwilola@gmail.com</a></footer>
<script>if('serviceWorker' in navigator)navigator.serviceWorker.register('/sw.js')</script></body></html>"""

T = {"base.html": BASE}
T["login.html"] = """{% extends "base.html" %}{% block body %}
<div class="card" style="max-width:420px;margin:auto"><h2>Sign in</h2>
<form method="post">{{ csrf }}
<label>Email or registration number<input name="id" required autofocus></label>
<label>Password<input name="pw" type="password" required></label>
<button>Sign in</button></form>
<p class="mu">New student? <a href="{{ url_for('register') }}">Create your account</a></p></div>{% endblock %}"""

T["register.html"] = """{% extends "base.html" %}{% block body %}
<div class="card" style="max-width:480px;margin:auto"><h2>Student registration</h2>
<form method="post">{{ csrf }}
<label>Full name<input name="name" required></label>
<label>Registration number<input name="reg_no" required></label>
<label>Email<input name="email" type="email" required></label>
<label>Phone<input name="phone" type="tel"></label>
<label>Course<input value="{{ course }}" readonly></label>
<label>Year of study<select name="year">{% for y in (1,2,3) %}<option value="{{ y }}">Year {{ y }}</option>{% endfor %}</select></label>
<label>Password (min. 6 characters)<input name="pw" type="password" minlength="6" required></label>
<button>Register</button></form>
<p class="mu">Already registered? <a href="{{ url_for('login') }}">Sign in</a></p></div>{% endblock %}"""

T["dashboard.html"] = """{% extends "base.html" %}{% block body %}
<div class="card"><h2>Hello, {{ user.name }}</h2>
<p class="mu">{{ user.reg_no }} &middot; Year {{ user.year }} &middot; {{ course }}</p>
{% if done %}<p class="Present"><b>Attendance recorded for today.</b></p>
{% else %}<form method="post" action="{{ url_for('mark') }}">{{ csrf }}
<button style="font-size:18px;padding:14px 24px">Mark me present today</button></form>{% endif %}</div>
<div class="card"><b style="font-size:22px">{{ pct }}%</b> <span class="mu">attendance rate &middot; {{ rows|length }} recorded days</span></div>
<div class="card tbl"><table><tr><th>Date</th><th>Time</th><th>Status</th></tr>
{% for r in rows %}<tr><td>{{ r.day }}</td><td>{{ r.time }}</td><td class="{{ r.status }}">{{ r.status }}</td></tr>
{% else %}<tr><td colspan="3" class="mu">No attendance yet. Mark your first day above.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T["admin.html"] = """{% extends "base.html" %}{% block body %}
<div class="card"><h3>Notifications</h3>
{% for n in notes %}<div class="mu">{% if not n.seen %}&#128276; {% endif %}{{ n.at }} &mdash; {{ n.msg }}</div>
{% else %}<div class="mu">No notifications yet.</div>{% endfor %}</div>
<div class="card"><form class="row" method="get">
<input type="date" name="day" value="{{ day }}"><input name="q" value="{{ q }}" placeholder="Search name or reg. number">
<button>Filter</button><a class="btn" href="{{ url_for('export') }}">Export CSV</a></form>
<form method="post" action="{{ url_for('absent') }}" style="margin-top:12px">{{ csrf }}<input type="hidden" name="day" value="{{ day }}">
<button>Mark unmarked students absent for {{ day }}</button></form></div>
<div class="card tbl"><table><tr><th>Reg No</th><th>Name</th><th>Year</th><th>Time</th><th>Status ({{ day }})</th><th></th></tr>
{% for s in students %}<tr><td>{{ s.reg_no }}</td><td>{{ s.name }}</td><td>{{ s.year }}</td><td>{{ s.time or '-' }}</td>
<td><form method="post" action="{{ url_for('set_status') }}">{{ csrf }}
<input type="hidden" name="uid" value="{{ s.id }}"><input type="hidden" name="day" value="{{ day }}">
<select name="status" onchange="this.form.submit()" style="width:auto;margin:0">
<option value="" disabled {{ 'selected' if not s.status }}>Not marked</option>
{% for o in ['Present','Late','Absent'] %}<option {{ 'selected' if s.status==o }}>{{ o }}</option>{% endfor %}</select></form></td>
<td><div class="row"><a href="{{ url_for('edit', uid=s.id) }}">Edit</a>
<form method="post" action="{{ url_for('delete', uid=s.id) }}" onsubmit="return confirm('Delete this student and all records?')">{{ csrf }}
<button style="padding:4px 10px;background:#b91c1c;color:#fff">Delete</button></form></div></td></tr>
{% else %}<tr><td colspan="6" class="mu">No students found.</td></tr>{% endfor %}</table></div>{% endblock %}"""

T["edit.html"] = """{% extends "base.html" %}{% block body %}
<div class="card" style="max-width:480px;margin:auto"><h2>Update student</h2>
<form method="post">{{ csrf }}
<label>Full name<input name="name" value="{{ s.name }}" required></label>
<label>Registration number<input name="reg_no" value="{{ s.reg_no }}" required></label>
<label>Email<input name="email" type="email" value="{{ s.email }}" required></label>
<label>Phone<input name="phone" value="{{ s.phone or '' }}"></label>
<label>Year<select name="year">{% for y in (1,2,3) %}<option value="{{ y }}" {{ 'selected' if s.year==y }}>Year {{ y }}</option>{% endfor %}</select></label>
<label>New password (leave empty to keep current)<input name="pw" type="password" minlength="6"></label>
<button>Save changes</button> <a href="{{ url_for('admin') }}">Cancel</a></form></div>{% endblock %}"""

app.jinja_loader = DictLoader(T)

# ---------------------------------------------------------------- database
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, reg_no TEXT UNIQUE, email TEXT UNIQUE,
  phone TEXT, year INTEGER, pw TEXT, role TEXT DEFAULT 'student', created TEXT);
CREATE TABLE IF NOT EXISTS attendance(id INTEGER PRIMARY KEY, user_id INTEGER, day TEXT, time TEXT, status TEXT,
  UNIQUE(user_id, day));
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, msg TEXT, at TEXT, seen INTEGER DEFAULT 0);
"""


def now():
    return datetime.now(EAT)


def stamp():
    return now().strftime("%Y-%m-%d %H:%M")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_):
    d = g.pop("db", None)
    if d:
        d.close()


def init():
    with sqlite3.connect(DB) as c:
        c.executescript(SCHEMA)
        if not c.execute("SELECT 1 FROM users WHERE role='admin'").fetchone():
            pw = os.environ.get("ADMIN_PASSWORD") or secrets.token_urlsafe(9)
            c.execute("INSERT INTO users(name,reg_no,email,pw,role,created) VALUES(?,?,?,?,?,?)",
                      ("Administrator", "ADMIN", ADMIN_EMAIL, generate_password_hash(pw), "admin", stamp()))
            print(f"\n*** ADMIN CREATED -> email: {ADMIN_EMAIL}  password: {pw} ***\n")


def notify(msg):
    """Save a notification for the admin; also email it if SMTP_* env vars are set."""
    db().execute("INSERT INTO notes(msg,at) VALUES(?,?)", (msg, stamp()))
    db().commit()
    if os.environ.get("SMTP_HOST"):
        try:
            m = EmailMessage()
            m["Subject"], m["From"], m["To"] = "IAA IT Attendance alert", os.environ["SMTP_USER"], ADMIN_EMAIL
            m.set_content(msg)
            with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587)), timeout=10) as s:
                s.starttls()
                s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
                s.send_message(m)
        except Exception as e:
            print("Email failed:", e)


# ---------------------------------------------------------------- security
def me():
    uid = session.get("uid")
    return db().execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone() if uid else None


def login_required(role=None):
    def deco(f):
        @wraps(f)
        def w(*a, **k):
            u = me()
            if not u:
                return redirect(url_for("login"))
            if role and u["role"] != role:
                abort(403)
            g.user = u
            return f(*a, **k)
        return w
    return deco


@app.before_request
def csrf_check():
    if request.method == "POST" and (not session.get("csrf") or request.form.get("csrf") != session["csrf"]):
        abort(400)


@app.context_processor
def inject():
    session.setdefault("csrf", secrets.token_hex(16))
    return dict(csrf=Markup(f'<input type="hidden" name="csrf" value="{session["csrf"]}">'),
                user=me(), course=COURSE)


# ---------------------------------------------------------------- auth routes
@app.route("/")
def home():
    u = me()
    if not u:
        return redirect(url_for("login"))
    return redirect(url_for("admin" if u["role"] == "admin" else "dashboard"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        f = {k: request.form.get(k, "").strip() for k in ("name", "reg_no", "email", "phone", "year", "pw")}
        if not (f["name"] and f["reg_no"] and f["email"]) or f["year"] not in ("1", "2", "3") or len(f["pw"]) < 6:
            flash("Fill in all required fields. Password needs at least 6 characters.")
        else:
            try:
                db().execute("INSERT INTO users(name,reg_no,email,phone,year,pw,created) VALUES(?,?,?,?,?,?,?)",
                             (f["name"], f["reg_no"].upper(), f["email"].lower(), f["phone"], int(f["year"]),
                              generate_password_hash(f["pw"]), stamp()))
                db().commit()
                notify(f"New registration: {f['name']} ({f['reg_no'].upper()}), Year {f['year']}, {COURSE}")
                flash("Registration complete. Please sign in.")
                return redirect(url_for("login"))
            except sqlite3.IntegrityError:
                flash("That email or registration number is already registered.")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        k = request.form.get("id", "").strip()
        u = db().execute("SELECT * FROM users WHERE email=? OR reg_no=?", (k.lower(), k.upper())).fetchone()
        if u and check_password_hash(u["pw"], request.form.get("pw", "")):
            session.clear()
            session["uid"] = u["id"]
            return redirect(url_for("home"))
        flash("Wrong email, registration number or password.")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# ---------------------------------------------------------------- student
@app.route("/dashboard")
@login_required("student")
def dashboard():
    rows = db().execute("SELECT * FROM attendance WHERE user_id=? ORDER BY day DESC", (g.user["id"],)).fetchall()
    present = sum(r["status"] in ("Present", "Late") for r in rows)
    pct = round(100 * present / len(rows)) if rows else 0
    done = any(r["day"] == now().strftime("%Y-%m-%d") for r in rows)
    return render_template("dashboard.html", rows=rows, pct=pct, done=done)


@app.post("/mark")
@login_required("student")
def mark():
    n = now()
    try:
        db().execute("INSERT INTO attendance(user_id,day,time,status) VALUES(?,?,?,?)",
                     (g.user["id"], n.strftime("%Y-%m-%d"), n.strftime("%H:%M"), "Present"))
        db().commit()
        notify(f"{g.user['name']} ({g.user['reg_no']}) marked attendance at {n:%H:%M}")
        flash("Attendance recorded.")
    except sqlite3.IntegrityError:
        flash("You already marked attendance today.")
    return redirect(url_for("dashboard"))


# ---------------------------------------------------------------- admin
@app.route("/admin")
@login_required("admin")
def admin():
    day = request.args.get("day") or now().strftime("%Y-%m-%d")
    q = f"%{request.args.get('q', '').strip()}%"
    c = db()
    students = c.execute(
        "SELECT u.*, a.status, a.time FROM users u LEFT JOIN attendance a ON a.user_id=u.id AND a.day=? "
        "WHERE u.role='student' AND (u.name LIKE ? OR u.reg_no LIKE ?) ORDER BY u.year, u.name", (day, q, q)).fetchall()
    notes = c.execute("SELECT * FROM notes ORDER BY id DESC LIMIT 20").fetchall()
    c.execute("UPDATE notes SET seen=1")
    c.commit()
    return render_template("admin.html", students=students, notes=notes, day=day, q=request.args.get("q", ""))


@app.post("/admin/status")
@login_required("admin")
def set_status():
    st = request.form.get("status")
    if st not in ("Present", "Late", "Absent"):
        abort(400)
    db().execute("INSERT INTO attendance(user_id,day,time,status) VALUES(?,?,?,?) "
                 "ON CONFLICT(user_id,day) DO UPDATE SET status=excluded.status",
                 (request.form["uid"], request.form["day"], "admin", st))
    db().commit()
    return redirect(request.referrer or url_for("admin"))


@app.post("/admin/absent")
@login_required("admin")
def absent():
    db().execute("INSERT OR IGNORE INTO attendance(user_id,day,time,status) "
                 "SELECT id,?,'admin','Absent' FROM users WHERE role='student'", (request.form["day"],))
    db().commit()
    return redirect(request.referrer or url_for("admin"))


@app.route("/admin/student/<int:uid>", methods=["GET", "POST"])
@login_required("admin")
def edit(uid):
    s = db().execute("SELECT * FROM users WHERE id=? AND role='student'", (uid,)).fetchone() or abort(404)
    if request.method == "POST":
        f = request.form
        try:
            db().execute("UPDATE users SET name=?,reg_no=?,email=?,phone=?,year=? WHERE id=?",
                         (f["name"].strip(), f["reg_no"].strip().upper(), f["email"].strip().lower(),
                          f["phone"].strip(), int(f["year"]), uid))
            if f.get("pw"):
                db().execute("UPDATE users SET pw=? WHERE id=?", (generate_password_hash(f["pw"]), uid))
            db().commit()
            flash("Student updated.")
            return redirect(url_for("admin"))
        except sqlite3.IntegrityError:
            flash("That email or registration number is already used.")
    return render_template("edit.html", s=s)


@app.post("/admin/delete/<int:uid>")
@login_required("admin")
def delete(uid):
    db().execute("DELETE FROM attendance WHERE user_id=?", (uid,))
    db().execute("DELETE FROM users WHERE id=? AND role='student'", (uid,))
    db().commit()
    flash("Student deleted.")
    return redirect(url_for("admin"))


@app.route("/admin/export")
@login_required("admin")
def export():
    rows = db().execute("SELECT u.reg_no,u.name,u.year,a.day,a.time,a.status FROM attendance a "
                        "JOIN users u ON u.id=a.user_id ORDER BY a.day DESC,u.name").fetchall()
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Reg No", "Name", "Year", "Date", "Time", "Status"])
    w.writerows([tuple(r) for r in rows])
    return Response(out.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=iaa_it_attendance.csv"})


# ---------------------------------------------------------------- PWA (app mode)
@app.route("/manifest.json")
def manifest():
    return {"name": "IAA IT Attendance", "short_name": "IAA IT", "start_url": "/", "display": "standalone",
            "background_color": "#0e1514", "theme_color": "#0f766e",
            "icons": [{"src": "/icon.svg", "sizes": "any", "type": "image/svg+xml"}]}


@app.route("/sw.js")
def sw():
    return Response("self.addEventListener('install',e=>self.skipWaiting());"
                    "self.addEventListener('fetch',()=>{});", mimetype="application/javascript")


@app.route("/icon.svg")
def icon():
    return Response('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" '
                    'fill="#0f766e"/><text x="32" y="41" font-size="24" font-weight="700" text-anchor="middle" '
                    'fill="#fff" font-family="sans-serif">IAA</text></svg>', mimetype="image/svg+xml")


init()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
