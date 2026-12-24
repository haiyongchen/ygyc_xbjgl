#!/usr/bin/env python3
"""阳光优采询价增品业务管理 — single-server app with SQLite and on-disk attachments."""

from __future__ import annotations

import errno
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA = ROOT / "data"
DB_PATH = DATA / "xunjia.db"
ATTACH_DIR = DATA / "attachments"
DEFAULT_PORT = 8082
WINDOWS = os.name == "nt"


def read_port() -> int:
    raw = os.environ.get("PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    if not raw.isdigit() or not 1 <= int(raw) <= 65535:
        raise SystemExit(f"环境变量 PORT 的值「{raw}」不是有效端口，请填 1 到 65535 之间的数字。")
    return int(raw)


def read_base_path() -> str:
    raw = os.environ.get("BASE_PATH", "/xbjgl").strip().replace("\\", "/")
    if raw in ("", "/"):
        return ""
    parts = [part for part in raw.split("/") if part]
    if not parts or any(part in (".", "..") for part in parts):
        raise SystemExit(f"环境变量 BASE_PATH 的值「{raw}」不是有效路径。")
    if any(not re.fullmatch(r"[A-Za-z0-9._~-]+", part) for part in parts):
        raise SystemExit(f"环境变量 BASE_PATH 的值「{raw}」不是有效路径。")
    return "/" + "/".join(parts)


HOST = os.environ.get("HOST", "0.0.0.0")
PORT = read_port()
BASE_PATH = read_base_path()
TZ = timezone(timedelta(hours=8))
SESSION_COOKIE = "ygyc_session"
SESSION_DAYS = 14
MAX_UPLOAD = 20 * 1024 * 1024
TYPES = ("同参议价", "增参单个", "增参清单", "本地供应商增品")
LIST_STEPS = (
    "联系电商新增商品",
    "中资确认及zzsku赋码",
    "电商商品编码映射",
    "中资价格区间校验",
    "推送对应专区",
    "回传各专区链接",
)
NUMBER_RE = re.compile(r"^\d+(?:\.\d+)?$")
DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?$")

_lock = threading.RLock()


def load_zones() -> dict:
    return json.loads((ROOT / "zones.json").read_text(encoding="utf-8"))


def zone_names() -> set[str]:
    return {item["name"] for item in load_zones()["zones"]}


def require_number(value: str, label: str, required: bool = False) -> str:
    text = str(value or "").strip()
    if not text:
        if required:
            raise ValueError(f"{label}只能填写数字")
        return ""
    if not NUMBER_RE.match(text):
        raise ValueError(f"{label}只能填写数字")
    return text


def require_datetime(value: str, label: str, required: bool = False) -> str:
    text = str(value or "").strip().replace("T", " ")
    if not text:
        if required:
            raise ValueError(f"{label}请选择日期和时间")
        return ""
    if not DATETIME_RE.match(text):
        raise ValueError(f"{label}格式应为年-月-日 时:分，或仅保留原来的日期")
    return text


def require_zone(value: str, previous: str = "") -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if text in zone_names() or (previous and text == previous):
        return text
    raise ValueError("专区请从清单中选择")


def now_dt() -> datetime:
    return datetime.now(TZ)


def now_text() -> str:
    return now_dt().strftime("%Y-%m-%d %H:%M")


def today_text() -> str:
    return now_dt().strftime("%Y-%m-%d")


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 120000)
    return salt, digest.hex()


def check_password(password: str, salt: str, stored: str) -> bool:
    _, digest = hash_password(password, salt)
    return hmac.compare_digest(digest, stored)


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = connect()
        try:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                  id INTEGER PRIMARY KEY,
                  account TEXT UNIQUE NOT NULL,
                  salt TEXT NOT NULL,
                  password_hash TEXT NOT NULL,
                  name TEXT NOT NULL,
                  label TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                  token TEXT PRIMARY KEY,
                  user_id INTEGER NOT NULL REFERENCES users(id),
                  expires_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS demands (
                  id TEXT PRIMARY KEY,
                  time TEXT NOT NULL,
                  zone TEXT NOT NULL DEFAULT '',
                  unit TEXT NOT NULL DEFAULT '',
                  getter TEXT NOT NULL DEFAULT '',
                  owner TEXT NOT NULL DEFAULT '',
                  last_by TEXT NOT NULL DEFAULT '',
                  real TEXT NOT NULL DEFAULT '真实需求',
                  budget TEXT NOT NULL DEFAULT '',
                  goods TEXT NOT NULL DEFAULT '',
                  qty TEXT NOT NULL DEFAULT '',
                  type TEXT NOT NULL,
                  urgency TEXT NOT NULL DEFAULT '普通',
                  due TEXT NOT NULL DEFAULT '',
                  status TEXT NOT NULL DEFAULT '已登记',
                  category TEXT NOT NULL DEFAULT '',
                  origin TEXT NOT NULL DEFAULT '',
                  before_price TEXT NOT NULL DEFAULT '',
                  after_price TEXT NOT NULL DEFAULT '',
                  feedback TEXT NOT NULL DEFAULT '',
                  selected TEXT NOT NULL DEFAULT '',
                  deal TEXT NOT NULL DEFAULT '',
                  order_time TEXT NOT NULL DEFAULT '',
                  list_steps TEXT NOT NULL DEFAULT '[0,0,0,0,0,0]',
                  links TEXT NOT NULL DEFAULT '',
                  local_json TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS quotes (
                  id INTEGER PRIMARY KEY,
                  demand_id TEXT NOT NULL REFERENCES demands(id) ON DELETE CASCADE,
                  sup TEXT NOT NULL DEFAULT '',
                  stock TEXT NOT NULL DEFAULT '有货',
                  price TEXT NOT NULL DEFAULT '',
                  valid TEXT NOT NULL DEFAULT '',
                  lead TEXT NOT NULL DEFAULT '',
                  chosen INTEGER NOT NULL DEFAULT 0,
                  push INTEGER NOT NULL DEFAULT 0,
                  before_price TEXT NOT NULL DEFAULT '',
                  after_price TEXT NOT NULL DEFAULT '',
                  created_at TEXT NOT NULL,
                  created_by TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS attachments (
                  id INTEGER PRIMARY KEY,
                  demand_id TEXT NOT NULL REFERENCES demands(id) ON DELETE CASCADE,
                  filename TEXT NOT NULL,
                  stored_name TEXT NOT NULL,
                  storage_path TEXT NOT NULL,
                  size INTEGER NOT NULL DEFAULT 0,
                  uploaded_by TEXT NOT NULL DEFAULT '',
                  uploaded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS abnormals (
                  id TEXT PRIMARY KEY,
                  date TEXT NOT NULL DEFAULT '',
                  zone TEXT NOT NULL DEFAULT '',
                  buyer TEXT NOT NULL DEFAULT '',
                  sup TEXT NOT NULL DEFAULT '',
                  cat TEXT NOT NULL DEFAULT '',
                  detail TEXT NOT NULL DEFAULT '',
                  contact TEXT NOT NULL DEFAULT '',
                  plan TEXT NOT NULL DEFAULT '',
                  status TEXT NOT NULL DEFAULT '处理中',
                  up TEXT NOT NULL DEFAULT '否',
                  done TEXT NOT NULL DEFAULT '',
                  owner TEXT NOT NULL DEFAULT '',
                  last_by TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS issues (
                  id TEXT PRIMARY KEY,
                  sup TEXT NOT NULL DEFAULT '',
                  order_id TEXT NOT NULL DEFAULT '',
                  detail TEXT NOT NULL DEFAULT '',
                  plan TEXT NOT NULL DEFAULT '',
                  sla TEXT NOT NULL DEFAULT '',
                  repeat TEXT NOT NULL DEFAULT '否',
                  status TEXT NOT NULL DEFAULT '整改中',
                  owner TEXT NOT NULL DEFAULT '',
                  last_by TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS logs (
                  id INTEGER PRIMARY KEY,
                  kind TEXT NOT NULL,
                  rec_id TEXT NOT NULL,
                  time TEXT NOT NULL,
                  user TEXT NOT NULL,
                  action TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS demand_id_seq (
                  day TEXT PRIMARY KEY,
                  seq INTEGER NOT NULL
                );
                """
            )
            seed_demand_seq(conn)
            conn.commit()
        finally:
            conn.close()


def add_log(conn: sqlite3.Connection, kind: str, rec_id: str, user: str, action: str) -> None:
    conn.execute(
        "INSERT INTO logs(kind, rec_id, time, user, action) VALUES (?,?,?,?,?)",
        (kind, rec_id, now_text(), user, action),
    )


def demand_seq_parts(demand_id: str) -> tuple[str, int] | None:
    if not demand_id.startswith("XQ") or len(demand_id) < 11:
        return None
    day, tail = demand_id[2:10], demand_id[10:]
    if not day.isdigit() or not tail.isdigit():
        return None
    return day, int(tail)


def remember_demand_seq(conn: sqlite3.Connection, day: str, seq: int) -> None:
    conn.execute(
        """INSERT INTO demand_id_seq(day, seq) VALUES(?,?)
           ON CONFLICT(day) DO UPDATE SET seq=MAX(demand_id_seq.seq, excluded.seq)""",
        (day, seq),
    )


def seed_demand_seq(conn: sqlite3.Connection) -> None:
    """Keep the highest demand number already issued, including numbers later deleted."""
    best: dict[str, int] = {}
    for row in conn.execute("SELECT id FROM demands WHERE id LIKE 'XQ%'"):
        parts = demand_seq_parts(row["id"])
        if parts:
            day, seq = parts
            best[day] = max(best.get(day, 0), seq)
    for day, seq in best.items():
        remember_demand_seq(conn, day, seq)


def next_id(conn: sqlite3.Connection, table: str, prefix: str) -> str:
    day = now_dt().strftime("%Y%m%d")
    like = f"{prefix}{day}%"
    row = conn.execute(f"SELECT id FROM {table} WHERE id LIKE ? ORDER BY id DESC LIMIT 1", (like,)).fetchone()
    seq = 1
    if row:
        tail = row["id"][len(prefix) + 8 :]
        if tail.isdigit():
            seq = int(tail) + 1
    return f"{prefix}{day}{seq:03d}"


def next_demand_id(conn: sqlite3.Connection) -> str:
    day = now_dt().strftime("%Y%m%d")
    like = f"XQ{day}%"
    row = conn.execute("SELECT id FROM demands WHERE id LIKE ? ORDER BY id DESC LIMIT 1", (like,)).fetchone()
    existing = 0
    if row:
        parts = demand_seq_parts(row["id"])
        if parts:
            existing = parts[1]
    stored_row = conn.execute("SELECT seq FROM demand_id_seq WHERE day=?", (day,)).fetchone()
    stored = stored_row["seq"] if stored_row else 0
    seq = max(existing, stored) + 1
    remember_demand_seq(conn, day, seq)
    return f"XQ{day}{seq:03d}"


PAGE_SIZES = (20, 50, 100)


def like_text(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def page_args(parsed) -> tuple[int, int, bool, str]:
    query = parse_qs(parsed.query)
    raw_size = (query.get("size") or ["20"])[0]
    size = int(raw_size) if raw_size.isdigit() and int(raw_size) in PAGE_SIZES else 20
    raw_page = (query.get("page") or ["1"])[0]
    page = int(raw_page) if raw_page.isdigit() and int(raw_page) > 0 else 1
    mine = (query.get("mine") or ["0"])[0] == "1"
    keyword = (query.get("kw") or [""])[0].strip()
    return page, size, mine, keyword


def page_window(total: int, page: int, size: int) -> tuple[int, int, int]:
    pages = max(1, (total + size - 1) // size) if total else 1
    if page > pages:
        page = pages
    return page, pages, (page - 1) * size


def remove_attachment_dir(demand_id: str) -> str:
    """Remove data/attachments/<demand id>/. Return an empty string on success."""
    folder = (ATTACH_DIR / demand_id).resolve()
    root = ATTACH_DIR.resolve()
    if folder.parent != root:
        return "附件目录不在允许的位置"
    if not folder.exists():
        return ""
    try:
        shutil.rmtree(folder)
    except OSError as e:
        return str(e)
    return ""


def next_issue_id(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT id FROM issues ORDER BY id DESC LIMIT 1").fetchone()
    n = 1
    if row and row["id"].startswith("WT-"):
        tail = row["id"][3:]
        if tail.isdigit():
            n = int(tail) + 1
    return f"WT-{n:03d}"



def row_user(row: sqlite3.Row | None) -> dict | None:
    if not row:
        return None
    return {"account": row["account"], "name": row["name"], "label": row["label"]}


def logs_for(conn: sqlite3.Connection, kind: str, rec_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT time, user, action FROM logs WHERE kind=? AND rec_id=? ORDER BY id DESC",
        (kind, rec_id),
    ).fetchall()
    return [{"time": r["time"], "user": r["user"], "action": r["action"]} for r in rows]


def demand_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    quotes = conn.execute(
        "SELECT * FROM quotes WHERE demand_id=? ORDER BY id", (row["id"],)
    ).fetchall()
    atts = conn.execute(
        "SELECT id, filename, storage_path, size, uploaded_by, uploaded_at FROM attachments WHERE demand_id=? ORDER BY id",
        (row["id"],),
    ).fetchall()
    local = json.loads(row["local_json"]) if row["local_json"] else None
    return {
        "id": row["id"],
        "time": row["time"],
        "zone": row["zone"],
        "unit": row["unit"],
        "getter": row["getter"],
        "owner": row["owner"],
        "lastBy": row["last_by"],
        "real": row["real"],
        "budget": row["budget"],
        "goods": row["goods"],
        "qty": row["qty"],
        "type": row["type"],
        "urgency": row["urgency"],
        "due": row["due"],
        "status": row["status"],
        "category": row["category"],
        "origin": row["origin"],
        "before": row["before_price"],
        "after": row["after_price"],
        "feedback": row["feedback"],
        "selected": row["selected"],
        "deal": row["deal"],
        "orderTime": row["order_time"],
        "list": json.loads(row["list_steps"] or "[0,0,0,0,0,0]"),
        "links": row["links"],
        "local": local,
        "quotes": [
            {
                "id": q["id"],
                "sup": q["sup"],
                "stock": q["stock"],
                "price": q["price"],
                "valid": q["valid"],
                "lead": q["lead"],
                "chosen": bool(q["chosen"]),
                "push": bool(q["push"]),
                "before": q["before_price"],
                "after": q["after_price"],
                "createdAt": q["created_at"],
                "by": q["created_by"],
            }
            for q in quotes
        ],
        "attachments": [
            {
                "id": a["id"],
                "name": a["filename"],
                "storage": a["storage_path"],
                "size": a["size"],
                "uploadedBy": a["uploaded_by"],
                "uploadedAt": a["uploaded_at"],
            }
            for a in atts
        ],
        "logs": logs_for(conn, "demand", row["id"]),
    }


def abnormal_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "date": row["date"],
        "zone": row["zone"],
        "buyer": row["buyer"],
        "sup": row["sup"],
        "cat": row["cat"],
        "detail": row["detail"],
        "contact": row["contact"],
        "plan": row["plan"],
        "status": row["status"],
        "up": row["up"],
        "done": row["done"],
        "owner": row["owner"],
        "lastBy": row["last_by"],
        "logs": logs_for(conn, "abnormal", row["id"]),
    }


def issue_dict(conn: sqlite3.Connection, row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "sup": row["sup"],
        "order": row["order_id"],
        "detail": row["detail"],
        "plan": row["plan"],
        "sla": row["sla"],
        "repeat": row["repeat"],
        "status": row["status"],
        "owner": row["owner"],
        "lastBy": row["last_by"],
        "logs": logs_for(conn, "issue", row["id"]),
    }


def parse_hours(start: str, end: str) -> str:
    try:
        a = datetime.strptime(start[:16], "%Y-%m-%d %H:%M")
        b = datetime.strptime(end[:16], "%Y-%m-%d %H:%M")
        hours = (b - a).total_seconds() / 3600
        if hours < 0:
            return "—"
        return f"{hours:.1f}小时"
    except ValueError:
        return "—"


def parse_days(start: str, end: str) -> str:
    try:
        a = datetime.strptime(start[:10], "%Y-%m-%d")
        b = datetime.strptime(end[:10], "%Y-%m-%d")
        days = (b - a).days
        if days < 0:
            return "—"
        return f"{days}天"
    except ValueError:
        return "—"


def safe_filename(name: str) -> str:
    name = Path(name or "附件").name
    name = re.sub(r"[\\/:*?\"<>|]+", "_", name).strip() or "附件"
    return name[:180]


def stored_file(storage_path: str) -> Path:
    # Records written on Windows before this change hold backslashes, which Linux does not split on.
    return ROOT / storage_path.replace("\\", "/")


def parse_multipart(content_type: str, body: bytes) -> tuple[dict[str, str], list[dict]]:
    m = re.search(r"boundary=([^;]+)", content_type or "", re.I)
    if not m:
        raise ValueError("缺少 multipart boundary")
    boundary = m.group(1).strip().strip('"').encode("utf-8")
    fields: dict[str, str] = {}
    files: list[dict] = []
    parts = body.split(b"--" + boundary)
    for part in parts:
        if not part or part in (b"--", b"--\r\n", b"\r\n"):
            continue
        if part.startswith(b"--"):
            continue
        if part.startswith(b"\r\n"):
            part = part[2:]
        if part.endswith(b"\r\n"):
            part = part[:-2]
        header_blob, _, data = part.partition(b"\r\n\r\n")
        headers = header_blob.decode("utf-8", "replace")
        disp = ""
        for line in headers.split("\r\n"):
            if line.lower().startswith("content-disposition:"):
                disp = line
        name_m = re.search(r'name="([^"]+)"', disp)
        file_m = re.search(r'filename="([^"]*)"', disp)
        if not name_m:
            continue
        field = name_m.group(1)
        if file_m is not None:
            filename = file_m.group(1)
            if filename:
                files.append({"field": field, "filename": filename, "data": data})
        else:
            fields[field] = data.decode("utf-8", "replace")
    return fields, files


class Handler(BaseHTTPRequestHandler):
    server_version = "YGYC/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print("[%s] %s" % (now_text(), fmt % args))

    def send_json(self, payload, status=200, extra_headers=None):
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def send_error_json(self, message: str, status=400):
        self.send_json({"ok": False, "error": message}, status)

    def read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_UPLOAD + 1024 * 1024:
            raise ValueError("请求过大")
        return self.rfile.read(length) if length else b""

    def cookie_token(self) -> str:
        raw = self.headers.get("Cookie") or ""
        cookie = SimpleCookie()
        try:
            cookie.load(raw)
        except Exception:
            return ""
        morsel = cookie.get(SESSION_COOKIE)
        return morsel.value if morsel else ""

    def current_user(self, conn: sqlite3.Connection):
        token = self.cookie_token()
        if not token:
            return None
        row = conn.execute(
            """SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token=? AND s.expires_at > ?""",
            (token, now_text()),
        ).fetchone()
        return row

    def require_user(self, conn: sqlite3.Connection):
        user = self.current_user(conn)
        if not user:
            self.send_error_json("请先登录", 401)
            return None
        return user

    def redirect_home(self) -> None:
        self.send_response(302)
        self.send_header("Location", home_path())
        self.send_header("Content-Length", "0")
        self.end_headers()

    def request_path(self) -> str | None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if BASE_PATH and path in ("", "/"):
            self.redirect_home()
            return None
        if BASE_PATH and path == BASE_PATH:
            self.redirect_home()
            return None
        stripped = strip_base(path)
        if stripped is None:
            self.send_error(404, "Not Found")
            return None
        return stripped

    def do_GET(self):
        path = self.request_path()
        if path is None:
            return
        if path.startswith("/api/"):
            self.handle_api("GET", path, urlparse(self.path))
            return
        self.serve_static(path)

    def do_POST(self):
        path = self.request_path()
        if path is None:
            return
        self.handle_api("POST", path, urlparse(self.path))

    def do_PUT(self):
        path = self.request_path()
        if path is None:
            return
        self.handle_api("PUT", path, urlparse(self.path))

    def do_DELETE(self):
        path = self.request_path()
        if path is None:
            return
        self.handle_api("DELETE", path, urlparse(self.path))

    def serve_static(self, path: str):
        if path in ("", "/"):
            path = "/index.html"
        rel = path.lstrip("/")
        target = (STATIC / rel).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            self.send_error(404, "Not Found")
            return
        data = target.read_bytes()
        if target.name == "index.html":
            text = data.decode("utf-8")
            injected = f"<script>window.APP_BASE={json.dumps(BASE_PATH)};</script>"
            text = text.replace("<!--APP_BASE-->", injected)
            data = text.encode("utf-8")
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if target.suffix in {".html", ".js", ".css"}:
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_api(self, method: str, path: str, parsed):
        try:
            with _lock:
                conn = connect()
                try:
                    self.dispatch(conn, method, path, parsed)
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()
        except ValueError as e:
            self.send_error_json(str(e), 400)
        except Exception as e:
            self.send_error_json("服务器处理失败：" + str(e), 500)

    def dispatch(self, conn, method, path, parsed):
        if path == "/api/login" and method == "POST":
            return self.api_login(conn)
        if path == "/api/logout" and method == "POST":
            return self.api_logout(conn)
        if path == "/api/me" and method == "GET":
            user = self.current_user(conn)
            if not user:
                return self.send_error_json("请先登录", 401)
            return self.send_json({"ok": True, "user": row_user(user)})

        user = self.require_user(conn)
        if not user:
            return

        if path == "/api/zones" and method == "GET":
            return self.send_json({"ok": True, "zones": [z["name"] for z in load_zones()["zones"]]})
        if path == "/api/bootstrap" and method == "GET":
            return self.api_bootstrap(conn, user)
        if path == "/api/demands" and method == "GET":
            return self.api_list_demands(conn, user, parsed)
        if path == "/api/demands" and method == "POST":
            return self.api_create_demand(conn, user)
        if path == "/api/abnormals" and method == "GET":
            return self.api_list_abnormals(conn, user, parsed)
        if path == "/api/abnormals" and method == "POST":
            return self.api_create_abnormal(conn, user)
        if path == "/api/issues" and method == "GET":
            return self.api_list_issues(conn, user, parsed)
        if path == "/api/issues" and method == "POST":
            return self.api_create_issue(conn, user)
        if path == "/api/stats" and method == "GET":
            return self.api_stats(conn)

        m = re.fullmatch(r"/api/demands/([^/]+)", path)
        if m:
            demand_id = m.group(1)
            if method == "GET":
                return self.api_get_demand(conn, demand_id)
            if method == "PUT":
                return self.api_update_demand(conn, user, demand_id)
            if method == "DELETE":
                return self.api_delete_demand(conn, user, demand_id)

        m = re.fullmatch(r"/api/demands/([^/]+)/quotes", path)
        if m and method == "POST":
            return self.api_add_quote(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/choose", path)
        if m and method == "POST":
            return self.api_choose(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/feedback", path)
        if m and method == "POST":
            return self.api_feedback(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/order", path)
        if m and method == "POST":
            return self.api_order(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/step", path)
        if m and method == "POST":
            return self.api_step(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/local", path)
        if m and method == "POST":
            return self.api_local(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/links", path)
        if m and method == "POST":
            return self.api_links(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/attachments", path)
        if m and method == "POST":
            return self.api_upload(conn, user, m.group(1))

        m = re.fullmatch(r"/api/demands/([^/]+)/attachments/(\d+)", path)
        if m:
            if method == "GET":
                return self.api_download(conn, m.group(1), int(m.group(2)))
            if method == "DELETE":
                return self.api_delete_attachment(conn, user, m.group(1), int(m.group(2)))

        m = re.fullmatch(r"/api/abnormals/([^/]+)", path)
        if m and method == "PUT":
            return self.api_update_abnormal(conn, user, m.group(1))

        m = re.fullmatch(r"/api/issues/([^/]+)", path)
        if m and method == "PUT":
            return self.api_update_issue(conn, user, m.group(1))

        self.send_error_json("接口不存在", 404)

    def read_json(self) -> dict:
        raw = self.read_body()
        if not raw:
            return {}
        try:
            data = json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as e:
            raise ValueError("JSON 无法解析") from e
        if not isinstance(data, dict):
            raise ValueError("请求体必须是对象")
        return data

    def api_login(self, conn):
        data = self.read_json()
        account = str(data.get("account") or "").strip()
        password = str(data.get("password") or "")
        row = conn.execute("SELECT * FROM users WHERE account=?", (account,)).fetchone()
        if not row or not check_password(password, row["salt"], row["password_hash"]):
            return self.send_error_json("账号或密码不正确", 401)
        token = secrets.token_hex(24)
        expires = (now_dt() + timedelta(days=SESSION_DAYS)).strftime("%Y-%m-%d %H:%M")
        conn.execute("INSERT INTO sessions(token, user_id, expires_at) VALUES (?,?,?)", (token, row["id"], expires))
        cookie = f"{SESSION_COOKIE}={token}; Path={cookie_path()}; HttpOnly; SameSite=Lax; Max-Age={SESSION_DAYS*86400}"
        self.send_json({"ok": True, "user": row_user(row)}, extra_headers=[("Set-Cookie", cookie)])

    def api_logout(self, conn):
        token = self.cookie_token()
        if token:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        cookie = f"{SESSION_COOKIE}=; Path={cookie_path()}; HttpOnly; SameSite=Lax; Max-Age=0"
        self.send_json({"ok": True}, extra_headers=[("Set-Cookie", cookie)])

    def api_bootstrap(self, conn, user):
        counts = {
            "demands": conn.execute("SELECT COUNT(*) AS n FROM demands").fetchone()["n"],
            "abnormalOpen": conn.execute("SELECT COUNT(*) AS n FROM abnormals WHERE status<>'已闭环'").fetchone()["n"],
            "issueRepeat": conn.execute("SELECT COUNT(*) AS n FROM issues WHERE repeat='是'").fetchone()["n"],
        }
        self.send_json({"ok": True, "user": row_user(user), "counts": counts})

    def api_list_demands(self, conn, user, parsed):
        page, size, mine, keyword = page_args(parsed)
        query = parse_qs(parsed.query)
        typ = (query.get("type") or [""])[0].strip()
        where = []
        args: list = []
        if mine:
            where.append("(CASE WHEN owner<>'' THEN owner ELSE getter END)=?")
            args.append(user["label"])
        if typ and typ != "全部":
            where.append("type=?")
            args.append(typ)
        if keyword:
            where.append("(id LIKE ? ESCAPE '\\' OR goods LIKE ? ESCAPE '\\' OR unit LIKE ? ESCAPE '\\' OR getter LIKE ? ESCAPE '\\' OR zone LIKE ? ESCAPE '\\')")
            like = "%" + like_text(keyword) + "%"
            args.extend([like, like, like, like, like])
        clause = (" WHERE " + " AND ".join(where)) if where else ""
        total = conn.execute("SELECT COUNT(*) AS n FROM demands" + clause, args).fetchone()["n"]
        page, pages, offset = page_window(total, page, size)
        rows = conn.execute(
            "SELECT * FROM demands" + clause + " ORDER BY time DESC, id DESC LIMIT ? OFFSET ?",
            [*args, size, offset],
        ).fetchall()
        type_where = []
        type_args: list = []
        if mine:
            type_where.append("(CASE WHEN owner<>'' THEN owner ELSE getter END)=?")
            type_args.append(user["label"])
        if keyword:
            type_where.append("(id LIKE ? ESCAPE '\\' OR goods LIKE ? ESCAPE '\\' OR unit LIKE ? ESCAPE '\\' OR getter LIKE ? ESCAPE '\\' OR zone LIKE ? ESCAPE '\\')")
            like = "%" + like_text(keyword) + "%"
            type_args.extend([like, like, like, like, like])
        type_clause = (" WHERE " + " AND ".join(type_where)) if type_where else ""
        type_counts = {"全部": conn.execute("SELECT COUNT(*) AS n FROM demands" + type_clause, type_args).fetchone()["n"]}
        for name in TYPES:
            type_counts[name] = conn.execute(
                "SELECT COUNT(*) AS n FROM demands" + type_clause + (" AND " if type_clause else " WHERE ") + "type=?",
                [*type_args, name],
            ).fetchone()["n"]
        self.send_json({
            "ok": True,
            "items": [demand_dict(conn, row) for row in rows],
            "total": total,
            "page": page,
            "pages": pages,
            "size": size,
            "typeCounts": type_counts,
        })

    def api_list_abnormals(self, conn, user, parsed):
        page, size, mine, _keyword = page_args(parsed)
        where = " WHERE owner=?" if mine else ""
        args: list = [user["label"]] if mine else []
        total = conn.execute("SELECT COUNT(*) AS n FROM abnormals" + where, args).fetchone()["n"]
        page, pages, offset = page_window(total, page, size)
        rows = conn.execute(
            "SELECT * FROM abnormals" + where + " ORDER BY date DESC, id DESC LIMIT ? OFFSET ?",
            [*args, size, offset],
        ).fetchall()
        self.send_json({
            "ok": True,
            "items": [abnormal_dict(conn, row) for row in rows],
            "total": total,
            "page": page,
            "pages": pages,
            "size": size,
        })

    def api_list_issues(self, conn, user, parsed):
        page, size, mine, _keyword = page_args(parsed)
        where = " WHERE owner=?" if mine else ""
        args: list = [user["label"]] if mine else []
        total = conn.execute("SELECT COUNT(*) AS n FROM issues" + where, args).fetchone()["n"]
        page, pages, offset = page_window(total, page, size)
        rows = conn.execute(
            "SELECT * FROM issues" + where + " ORDER BY id DESC LIMIT ? OFFSET ?",
            [*args, size, offset],
        ).fetchall()
        self.send_json({
            "ok": True,
            "items": [issue_dict(conn, row) for row in rows],
            "total": total,
            "page": page,
            "pages": pages,
            "size": size,
        })

    def api_get_demand(self, conn, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def demand_fields(self, data: dict) -> dict:
        typ = str(data.get("type") or "").strip()
        if typ not in TYPES:
            raise ValueError("业务类型不正确")
        goods = str(data.get("goods") or "").strip()
        if not goods:
            raise ValueError("请填写商品或清单")
        previous = str(data.get("_previous_zone") or "")
        return {
            "type": typ,
            "zone": require_zone(data.get("zone"), previous),
            "category": str(data.get("category") or "").strip(),
            "goods": goods,
            "qty": require_number(data.get("qty"), "数量"),
            "budget": require_number(data.get("budget"), "客户预算"),
            "due": require_datetime(data.get("due"), "交期"),
            "unit": str(data.get("unit") or "").strip(),
            "real": str(data.get("real") or "真实需求").strip() or "真实需求",
            "urgency": str(data.get("urgency") or "普通").strip() or "普通",
            "origin": str(data.get("origin") or "").strip(),
            "before": require_number(data.get("before"), "调价前报价"),
            "after": require_number(data.get("after"), "调价后报价"),
        }

    def api_create_demand(self, conn, user):
        data = self.read_json()
        fields = self.demand_fields(data)
        demand_id = next_demand_id(conn)
        label = user["label"]
        local = ""
        if fields["type"] == "本地供应商增品":
            local = json.dumps(
                {"sup": "", "etype": "本地供应商", "brand": "", "market": "", "sale": "", "check": "", "ordered": "否"},
                ensure_ascii=False,
            )
        conn.execute(
            """INSERT INTO demands(
                id,time,zone,unit,getter,owner,last_by,real,budget,goods,qty,type,urgency,due,status,category,
                origin,before_price,after_price,feedback,selected,deal,order_time,list_steps,links,local_json
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                demand_id, now_text(), fields["zone"], fields["unit"], label, label, label, fields["real"],
                fields["budget"], fields["goods"], fields["qty"], fields["type"], fields["urgency"], fields["due"],
                "已登记", fields["category"], fields["origin"], fields["before"], fields["after"],
                "", "", "", "", "[0,0,0,0,0,0]", "", local,
            ),
        )
        add_log(conn, "demand", demand_id, label, "登记需求")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_update_demand(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        payload = self.read_json()
        payload["_previous_zone"] = row["zone"]
        fields = self.demand_fields(payload)
        local_json = row["local_json"]
        if fields["type"] == "本地供应商增品" and not local_json:
            local_json = json.dumps(
                {"sup": "", "etype": "本地供应商", "brand": "", "market": "", "sale": "", "check": "", "ordered": "否"},
                ensure_ascii=False,
            )
        if fields["type"] != "本地供应商增品":
            local_json = ""
        conn.execute(
            """UPDATE demands SET zone=?, unit=?, real=?, budget=?, goods=?, qty=?, type=?, urgency=?, due=?,
               category=?, origin=?, before_price=?, after_price=?, last_by=?, local_json=? WHERE id=?""",
            (
                fields["zone"], fields["unit"], fields["real"], fields["budget"], fields["goods"], fields["qty"],
                fields["type"], fields["urgency"], fields["due"], fields["category"], fields["origin"],
                fields["before"], fields["after"], user["label"], local_json, demand_id,
            ),
        )
        if fields["type"] != "增参清单":
            atts = conn.execute("SELECT * FROM attachments WHERE demand_id=?", (demand_id,)).fetchall()
            for a in atts:
                path = stored_file(a["storage_path"])
                if path.is_file():
                    path.unlink()
            conn.execute("DELETE FROM attachments WHERE demand_id=?", (demand_id,))
        add_log(conn, "demand", demand_id, user["label"], "编辑主单")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_delete_demand(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        parts = demand_seq_parts(row["id"])
        if parts:
            remember_demand_seq(conn, parts[0], parts[1])
        conn.execute("DELETE FROM attachments WHERE demand_id=?", (demand_id,))
        conn.execute("DELETE FROM quotes WHERE demand_id=?", (demand_id,))
        conn.execute("DELETE FROM demands WHERE id=?", (demand_id,))
        add_log(conn, "demand", demand_id, user["label"], "删除需求单")
        # Commit before touching files. A later file error must not roll the demand back
        # into a half-deleted state, and a failed commit must leave the files in place.
        conn.commit()
        problem = remove_attachment_dir(demand_id)
        if problem:
            return self.send_json({
                "ok": True,
                "warning": "需求单已删除，但附件目录未能删除：" + problem,
            })
        self.send_json({"ok": True})

    def api_add_quote(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        if row["type"] == "本地供应商增品":
            raise ValueError("本地供应商增品请登记本地供应商信息")
        data = self.read_json()
        sup = str(data.get("sup") or "").strip() or "未填写供应商"
        stock = str(data.get("stock") or "有货")
        price = require_number(data.get("price"), "含税报价")
        before = require_number(data.get("before"), "调价前报价")
        after = require_number(data.get("after"), "调价后报价")
        valid = str(data.get("valid") or "").strip()
        if valid and DATETIME_RE.match(valid.replace("T", " ")):
            valid = valid.replace("T", " ")
        conn.execute(
            """INSERT INTO quotes(demand_id,sup,stock,price,valid,lead,chosen,push,before_price,after_price,created_at,created_by)
               VALUES (?,?,?,?,?,?,0,?,?,?,?,?)""",
            (
                demand_id, sup, stock, price, valid,
                str(data.get("lead") or ""), 1 if str(data.get("push") or "否") == "是" else 0,
                before, after, now_text(), user["label"],
            ),
        )
        status = row["status"]
        if status == "已登记":
            status = "报价中"
        conn.execute("UPDATE demands SET status=?, last_by=? WHERE id=?", (status, user["label"], demand_id))
        add_log(conn, "demand", demand_id, user["label"], "登记报价 " + sup)
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_choose(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        data = self.read_json()
        quote_id = int(data.get("quoteId") or 0)
        quote = conn.execute("SELECT * FROM quotes WHERE id=? AND demand_id=?", (quote_id, demand_id)).fetchone()
        if not quote:
            return self.send_error_json("报价不存在", 404)
        if quote["stock"] != "有货":
            raise ValueError("无货报价不能选定")
        on = not bool(quote["chosen"])
        conn.execute("UPDATE quotes SET chosen=0 WHERE demand_id=?", (demand_id,))
        selected = ""
        status = row["status"]
        if on:
            conn.execute("UPDATE quotes SET chosen=1 WHERE id=?", (quote_id,))
            selected = quote["sup"]
            if status not in ("已下单", "已完成"):
                status = "已选定"
            action = "选定供应商 " + quote["sup"]
        else:
            if status == "已选定":
                status = "报价中"
            action = "取消选定"
        conn.execute(
            "UPDATE demands SET selected=?, status=?, last_by=? WHERE id=?",
            (selected, status, user["label"], demand_id),
        )
        add_log(conn, "demand", demand_id, user["label"], action)
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_feedback(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        feedback = str(self.read_json().get("feedback") or "")
        conn.execute("UPDATE demands SET feedback=?, last_by=? WHERE id=?", (feedback, user["label"], demand_id))
        add_log(conn, "demand", demand_id, user["label"], "填写询品反馈单")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_order(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        data = self.read_json()
        selected = str(data.get("selected") or "").strip()
        deal = require_number(data.get("deal"), "实际成交价")
        order_time = require_datetime(data.get("orderTime"), "下单时间") or now_text()
        local_json = row["local_json"]
        if local_json:
            local = json.loads(local_json)
            local["ordered"] = "是"
            local_json = json.dumps(local, ensure_ascii=False)
        conn.execute(
            "UPDATE demands SET selected=?, deal=?, order_time=?, status=?, last_by=?, local_json=? WHERE id=?",
            (selected, deal, order_time, "已下单", user["label"], local_json, demand_id),
        )
        add_log(conn, "demand", demand_id, user["label"], "登记下单结果")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_step(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        data = self.read_json()
        idx = int(data.get("index"))
        if idx < 0 or idx >= len(LIST_STEPS):
            raise ValueError("上架步骤不正确")
        steps = json.loads(row["list_steps"] or "[0,0,0,0,0,0]")
        steps[idx] = 0 if steps[idx] else 1
        status = row["status"]
        links = row["links"]
        if all(steps):
            status = "已完成"
            if not links:
                links = "已回传专区链接"
        conn.execute(
            "UPDATE demands SET list_steps=?, status=?, links=?, last_by=? WHERE id=?",
            (json.dumps(steps), status, links, user["label"], demand_id),
        )
        add_log(conn, "demand", demand_id, user["label"], ("完成" if steps[idx] else "取消") + "上架步骤：" + LIST_STEPS[idx])
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_local(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        if row["type"] != "本地供应商增品":
            raise ValueError("仅本地供应商增品可登记该信息")
        data = self.read_json()
        local = {
            "sup": str(data.get("sup") or "").strip(),
            "etype": str(data.get("etype") or "本地供应商").strip() or "本地供应商",
            "brand": str(data.get("brand") or "").strip(),
            "market": require_number(data.get("market"), "市场报价"),
            "sale": require_number(data.get("sale"), "销售定价"),
            "check": require_number(data.get("check"), "核比价格"),
            "ordered": str(data.get("ordered") or "否").strip() or "否",
        }
        selected = local["sup"] or row["selected"]
        status = row["status"]
        if status == "已登记" and local["sup"]:
            status = "报价中"
        conn.execute(
            "UPDATE demands SET local_json=?, selected=?, status=?, last_by=? WHERE id=?",
            (json.dumps(local, ensure_ascii=False), selected, status, user["label"], demand_id),
        )
        add_log(conn, "demand", demand_id, user["label"], "登记本地供应商信息")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_links(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        links = str(self.read_json().get("links") or "")
        conn.execute("UPDATE demands SET links=?, last_by=? WHERE id=?", (links, user["label"], demand_id))
        add_log(conn, "demand", demand_id, user["label"], "回传各专区链接")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_upload(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        if row["type"] != "增参清单":
            raise ValueError("仅增参清单可上传附件")
        ctype = self.headers.get("Content-Type") or ""
        if "multipart/form-data" not in ctype:
            raise ValueError("请使用文件上传")
        body = self.read_body()
        _, files = parse_multipart(ctype, body)
        if not files:
            raise ValueError("没有收到文件")
        folder = ATTACH_DIR / demand_id
        folder.mkdir(parents=True, exist_ok=True)
        saved = []
        for f in files:
            if len(f["data"]) > MAX_UPLOAD:
                raise ValueError(f["filename"] + " 超过20MB")
            filename = safe_filename(f["filename"])
            stored = secrets.token_hex(8) + "-" + filename
            path = folder / stored
            path.write_bytes(f["data"])
            rel = path.relative_to(ROOT).as_posix()
            conn.execute(
                """INSERT INTO attachments(demand_id,filename,stored_name,storage_path,size,uploaded_by,uploaded_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (demand_id, filename, stored, rel, len(f["data"]), user["label"], now_text()),
            )
            saved.append(filename)
        conn.execute("UPDATE demands SET last_by=? WHERE id=?", (user["label"], demand_id))
        add_log(conn, "demand", demand_id, user["label"], "上传清单附件 " + "、".join(saved))
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_download(self, conn, demand_id, att_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        if row["type"] != "增参清单":
            return self.send_error_json("该需求没有清单附件", 404)
        att = conn.execute(
            "SELECT * FROM attachments WHERE id=? AND demand_id=?", (att_id, demand_id)
        ).fetchone()
        if not att:
            return self.send_error_json("附件不存在", 404)
        path = stored_file(att["storage_path"]).resolve()
        if not str(path).startswith(str(ATTACH_DIR.resolve())) or not path.is_file():
            return self.send_error_json("附件文件缺失", 404)
        data = path.read_bytes()
        filename = att["filename"]
        encoded = filename.encode("utf-8")
        disp = "attachment; filename*=UTF-8''" + "".join("%%%02X" % b for b in encoded)
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Disposition", disp)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def api_delete_attachment(self, conn, user, demand_id, att_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        att = conn.execute(
            "SELECT * FROM attachments WHERE id=? AND demand_id=?", (att_id, demand_id)
        ).fetchone()
        if not att:
            return self.send_error_json("附件不存在", 404)
        path = stored_file(att["storage_path"])
        if path.is_file():
            path.unlink()
        conn.execute("DELETE FROM attachments WHERE id=?", (att_id,))
        conn.execute("UPDATE demands SET last_by=? WHERE id=?", (user["label"], demand_id))
        add_log(conn, "demand", demand_id, user["label"], "移除清单附件 " + att["filename"])
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_create_abnormal(self, conn, user):
        data = self.read_json()
        rec_id = str(data.get("id") or "").strip() or next_id(conn, "abnormals", "DD")
        if conn.execute("SELECT id FROM abnormals WHERE id=?", (rec_id,)).fetchone():
            raise ValueError("订单编号已存在")
        conn.execute(
            """INSERT INTO abnormals(id,date,zone,buyer,sup,cat,detail,contact,plan,status,up,done,owner,last_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rec_id,
                require_datetime(data.get("date"), "下单日期") or now_text(),
                require_zone(data.get("zone")),
                str(data.get("buyer") or ""),
                str(data.get("sup") or ""),
                str(data.get("cat") or ""),
                str(data.get("detail") or ""),
                str(data.get("contact") or ""),
                str(data.get("plan") or ""),
                "处理中",
                "否",
                "",
                user["label"],
                user["label"],
            ),
        )
        add_log(conn, "abnormal", rec_id, user["label"], "登记异常订单")
        row = conn.execute("SELECT * FROM abnormals WHERE id=?", (rec_id,)).fetchone()
        self.send_json({"ok": True, "abnormal": abnormal_dict(conn, row)})

    def api_update_abnormal(self, conn, user, rec_id):
        row = conn.execute("SELECT * FROM abnormals WHERE id=?", (rec_id,)).fetchone()
        if not row:
            return self.send_error_json("异常订单不存在", 404)
        data = self.read_json()
        status = str(data.get("status") or row["status"])
        up = str(data.get("up") or row["up"])
        done = str(data.get("done") or "")
        done = require_datetime(done, "完结日期")
        if status == "已闭环" and not done:
            done = now_text()
        if status == "已升级":
            up = "是"
        conn.execute(
            "UPDATE abnormals SET plan=?, status=?, up=?, done=?, last_by=? WHERE id=?",
            (str(data.get("plan") or ""), status, up, done, user["label"], rec_id),
        )
        add_log(conn, "abnormal", rec_id, user["label"], "处理异常订单，状态为" + status)
        row = conn.execute("SELECT * FROM abnormals WHERE id=?", (rec_id,)).fetchone()
        self.send_json({"ok": True, "abnormal": abnormal_dict(conn, row)})

    def api_create_issue(self, conn, user):
        data = self.read_json()
        rec_id = next_issue_id(conn)
        conn.execute(
            """INSERT INTO issues(id,sup,order_id,detail,plan,sla,repeat,status,owner,last_by)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                rec_id,
                str(data.get("sup") or ""),
                str(data.get("order") or ""),
                str(data.get("detail") or ""),
                str(data.get("plan") or ""),
                str(data.get("sla") or ""),
                str(data.get("repeat") or "否"),
                "整改中",
                user["label"],
                user["label"],
            ),
        )
        add_log(conn, "issue", rec_id, user["label"], "登记电商问题点")
        row = conn.execute("SELECT * FROM issues WHERE id=?", (rec_id,)).fetchone()
        self.send_json({"ok": True, "issue": issue_dict(conn, row)})

    def api_update_issue(self, conn, user, rec_id):
        row = conn.execute("SELECT * FROM issues WHERE id=?", (rec_id,)).fetchone()
        if not row:
            return self.send_error_json("问题点不存在", 404)
        data = self.read_json()
        status = str(data.get("status") or row["status"])
        conn.execute(
            "UPDATE issues SET repeat=?, status=?, detail=?, plan=?, sla=?, last_by=? WHERE id=?",
            (
                str(data.get("repeat") or row["repeat"]),
                status,
                str(data.get("detail") or ""),
                str(data.get("plan") or ""),
                str(data.get("sla") or ""),
                user["label"],
                rec_id,
            ),
        )
        add_log(conn, "issue", rec_id, user["label"], "处理问题点，状态为" + status)
        row = conn.execute("SELECT * FROM issues WHERE id=?", (rec_id,)).fetchone()
        self.send_json({"ok": True, "issue": issue_dict(conn, row)})

    def api_stats(self, conn):
        demands = [demand_dict(conn, r) for r in conn.execute("SELECT * FROM demands")]
        abnormals = [abnormal_dict(conn, r) for r in conn.execute("SELECT * FROM abnormals")]
        issues = [issue_dict(conn, r) for r in conn.execute("SELECT * FROM issues")]
        by_zone, by_getter, by_sup, cats = {}, {}, {}, {}
        for d in demands:
            by_zone[d["zone"] or "未填专区"] = by_zone.get(d["zone"] or "未填专区", 0) + 1
            by_getter[d["getter"] or "未填获取人"] = by_getter.get(d["getter"] or "未填获取人", 0) + 1
            for q in d["quotes"]:
                by_sup[q["sup"]] = by_sup.get(q["sup"], 0) + 1
            if d.get("local") and d["local"].get("sup"):
                by_sup[d["local"]["sup"]] = by_sup.get(d["local"]["sup"], 0) + 1
        for a in abnormals:
            cats[a["cat"] or "未分类"] = cats.get(a["cat"] or "未分类", 0) + 1
        quote_n = sum(len(d["quotes"]) for d in demands)
        selected = sum(1 for d in demands if d["selected"])
        ordered = sum(1 for d in demands if d["deal"])
        drops = []
        for d in demands:
            if d["type"] != "同参议价":
                continue
            try:
                b, a = float(d["before"]), float(d["after"])
                if b:
                    drops.append((b - a) / b * 100)
            except ValueError:
                pass
        avg_drop = f"{(sum(drops)/len(drops)):.1f}%" if drops else "—"
        response_rows = []
        for d in sorted(demands, key=lambda x: x["time"], reverse=True):
            first = ""
            times = [q["createdAt"] for q in d["quotes"] if q.get("createdAt")]
            if times:
                first = min(times)
            response_rows.append({
                "id": d["id"],
                "time": d["time"],
                "first": first or "—",
                "duration": parse_hours(d["time"], first) if first else "尚未报价",
            })
        handle_rows = []
        for a in abnormals:
            handle_rows.append({
                "id": a["id"],
                "date": a["date"],
                "done": a["done"] or "—",
                "duration": parse_days(a["date"], a["done"]) if a["done"] else "未完结",
                "status": a["status"],
            })
        self.send_json({
            "ok": True,
            "inquiry": {
                "demandCount": len(demands),
                "quoteCount": quote_n,
                "selected": selected,
                "ordered": ordered,
                "avgDrop": avg_drop,
                "byZone": list(by_zone.items()),
                "byGetter": list(by_getter.items()),
                "bySup": list(by_sup.items()),
                "response": response_rows,
            },
            "after": {
                "abnormalCount": len(abnormals),
                "openAb": sum(1 for a in abnormals if a["status"] != "已闭环"),
                "upAb": sum(1 for a in abnormals if a["up"] == "是"),
                "repeat": sum(1 for i in issues if i["repeat"] == "是"),
                "issueCount": len(issues),
                "cats": list(cats.items()),
                "issues": [[i["sup"] + ("（重复）" if i["repeat"] == "是" else ""), 1] for i in issues],
                "handle": handle_rows,
            },
        })


def setup_output() -> None:
    """Keep Chinese output from crashing a run whose output goes to a file or pipe.

    A console window always shows Chinese. A file or pipe uses the system code page,
    which cannot hold Chinese on every Windows machine, and is written in blocks.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace", line_buffering=True)
        except (AttributeError, ValueError):
            pass


def home_path() -> str:
    return (BASE_PATH or "") + "/"


def public_url(host: str, port: int) -> str:
    return f"http://{host}:{port}{home_path()}"


def cookie_path() -> str:
    return BASE_PATH or "/"


def strip_base(path: str) -> str | None:
    if not BASE_PATH:
        return path or "/"
    if path == BASE_PATH or path.startswith(BASE_PATH + "/"):
        rest = path[len(BASE_PATH):] or "/"
        return rest
    return None


def port_message(port: int) -> str:
    other = port + 1 if port < 65535 else DEFAULT_PORT
    example = f"set PORT={other}" if WINDOWS else f"export PORT={other}"
    return (
        f"端口 {port} 无法使用：已有其他程序在监听这个端口，或系统保留了它。\n"
        f"请换一个端口启动，例如先执行 {example} ，再启动服务。"
    )


def port_answers(host: str, port: int) -> bool:
    targets = ("127.0.0.1", "::1") if host in ("", "0.0.0.0", "::") else (host,)
    for target in targets:
        try:
            with socket.create_connection((target, port), timeout=0.5):
                return True
        except OSError:
            continue
    return False


class AppServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR lets a second program listen on a port that is already
    # taken, and the first program keeps answering. Take the port for this app alone.
    if WINDOWS:
        allow_reuse_address = False

        def server_bind(self):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()


def open_server(host: str = HOST, port: int = PORT) -> AppServer:
    """Listen on the port, or exit with a short message when it cannot be used."""
    # An exclusive IPv4 bind still succeeds next to a program listening on IPv6 (::).
    if WINDOWS and port_answers(host, port):
        raise SystemExit(port_message(port))
    try:
        return AppServer((host, port), Handler)
    except OSError as e:
        # Windows reports a taken port as WinError 10048 or 10013.
        if e.errno in (errno.EADDRINUSE, errno.EACCES) or getattr(e, "winerror", None) in (10013, 10048):
            raise SystemExit(port_message(port)) from None
        raise SystemExit(f"无法在 {host}:{port} 上启动服务：{e}") from None


def main():
    setup_output()
    init_db()
    httpd = open_server()
    print(f"阳光优采询价增品业务管理已启动：{public_url('127.0.0.1', PORT)}")
    print(f"数据文件：{DB_PATH}")
    print(f"附件目录：{ATTACH_DIR}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("服务已停止。")


if __name__ == "__main__":
    main()
