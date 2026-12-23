#!/usr/bin/env python3
"""阳光优采询价增品业务管理 — single-server app with SQLite and on-disk attachments."""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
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
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8080"))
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
DEMO_USERS = (
    ("wangqian", "123456", "王倩", "运营-王倩"),
    ("lina", "123456", "李娜", "运营-李娜"),
    ("zhaolei", "123456", "赵磊", "运营-赵磊"),
)

_lock = threading.RLock()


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
                """
            )
            if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
                seed(conn)
            conn.commit()
        finally:
            conn.close()


def add_log(conn: sqlite3.Connection, kind: str, rec_id: str, user: str, action: str) -> None:
    conn.execute(
        "INSERT INTO logs(kind, rec_id, time, user, action) VALUES (?,?,?,?,?)",
        (kind, rec_id, now_text(), user, action),
    )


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


def next_issue_id(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT id FROM issues ORDER BY id DESC LIMIT 1").fetchone()
    n = 1
    if row and row["id"].startswith("WT-"):
        tail = row["id"][3:]
        if tail.isdigit():
            n = int(tail) + 1
    return f"WT-{n:03d}"


def seed(conn: sqlite3.Connection) -> None:
    for account, password, name, label in DEMO_USERS:
        salt, digest = hash_password(password)
        conn.execute(
            "INSERT INTO users(account, salt, password_hash, name, label) VALUES (?,?,?,?,?)",
            (account, salt, digest, name, label),
        )

    demands = [
        {
            "id": "XQ20261223001",
            "time": "2026-12-23 09:12",
            "zone": "中煤专区",
            "unit": "某能源公司 / 山西太原",
            "getter": "运营-王倩",
            "owner": "运营-王倩",
            "last_by": "运营-王倩",
            "real": "真实需求",
            "budget": "12000",
            "goods": "A4复印纸 70g",
            "qty": "200箱",
            "type": "增参单个",
            "urgency": "普通",
            "due": "2026-12-26",
            "status": "报价中",
            "category": "办公用品",
            "feedback": "已向需求方反馈两家有货报价，京东含税价较低。",
            "quotes": [
                ("得力", "有货", "86.00", "2026-12-30", "3天", 0, 0, "", "", "2026-12-23 11:05"),
                ("京东", "有货", "84.50", "2026-12-29", "2天", 0, 1, "", "", "2026-12-23 11:20"),
                ("苏宁", "无货", "", "", "", 0, 0, "", "", "2026-12-23 11:40"),
            ],
        },
        {
            "id": "XQ20261222008",
            "time": "2026-12-22 15:40",
            "zone": "福利专区",
            "unit": "某集团工会 / 浙江杭州",
            "getter": "运营-李娜",
            "owner": "运营-李娜",
            "last_by": "运营-李娜",
            "real": "真实需求",
            "budget": "8600",
            "goods": "同款保温杯",
            "qty": "100个",
            "type": "同参议价",
            "urgency": "紧急",
            "due": "2026-12-24",
            "status": "已选定",
            "category": "日用百货",
            "origin": "晨光",
            "before_price": "72.00",
            "after_price": "66.50",
            "feedback": "同参比价后得力报价66.50，较原价72.00下降。",
            "selected": "得力",
            "quotes": [
                ("原供应商-晨光", "有货", "68.00", "2026-12-28", "4天", 0, 0, "72.00", "68.00", "2026-12-22 17:10"),
                ("得力", "有货", "66.50", "2026-12-27", "3天", 1, 1, "", "", "2026-12-22 17:25"),
            ],
        },
        {
            "id": "XQ20261221003",
            "time": "2026-12-21 11:05",
            "zone": "中煤专区",
            "unit": "某矿区 / 内蒙古鄂尔多斯",
            "getter": "运营-王倩",
            "owner": "运营-王倩",
            "last_by": "运营-王倩",
            "real": "真实需求",
            "budget": "45000",
            "goods": "劳保清单（手套、安全帽、反光背心）",
            "qty": "1批",
            "type": "增参清单",
            "urgency": "普通",
            "due": "2026-12-28",
            "status": "已下单",
            "category": "劳保用品",
            "feedback": "清单按整单报价，已选定震坤行。",
            "selected": "震坤行",
            "deal": "42600",
            "order_time": "2026-12-22 16:20",
            "list_steps": "[1,1,1,0,0,0]",
            "quotes": [
                ("震坤行", "有货", "42800", "2026-12-31", "5天", 1, 1, "", "", "2026-12-21 16:40"),
                ("西域", "有货", "44100", "2026-12-30", "6天", 0, 0, "", "", "2026-12-21 17:05"),
            ],
            "attachment": ("劳保清单.csv", "品名,规格,数量,单位\n手套,均码,200,双\n安全帽,白色,80,顶\n反光背心,均码,120,件\n"),
        },
        {
            "id": "XQ20261218012",
            "time": "2026-12-18 10:22",
            "zone": "本地专区",
            "unit": "某医院 / 江苏南京",
            "getter": "运营-赵磊",
            "owner": "运营-赵磊",
            "last_by": "运营-赵磊",
            "real": "真实需求",
            "budget": "3200",
            "goods": "定制科室标识牌",
            "qty": "40块",
            "type": "本地供应商增品",
            "urgency": "普通",
            "due": "2026-12-25",
            "status": "已完成",
            "category": "标识标牌",
            "feedback": "本地供应商已报价并完成下单。",
            "selected": "南京某某标牌厂",
            "deal": "78.00",
            "order_time": "2026-12-19 14:10",
            "list_steps": "[1,1,1,1,1,1]",
            "links": "中煤专区、福利专区链接已回传",
            "local": {
                "sup": "南京某某标牌厂",
                "etype": "本地供应商",
                "brand": "定制 / 30×20cm",
                "market": "90.00",
                "sale": "78.00",
                "check": "80.00",
                "ordered": "是",
            },
            "quotes": [],
        },
    ]
    for d in demands:
        conn.execute(
            """INSERT INTO demands(
                id,time,zone,unit,getter,owner,last_by,real,budget,goods,qty,type,urgency,due,status,category,
                origin,before_price,after_price,feedback,selected,deal,order_time,list_steps,links,local_json
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                d["id"], d["time"], d["zone"], d["unit"], d["getter"], d["owner"], d["last_by"], d["real"],
                d["budget"], d["goods"], d["qty"], d["type"], d["urgency"], d["due"], d["status"], d["category"],
                d.get("origin", ""), d.get("before_price", ""), d.get("after_price", ""), d.get("feedback", ""),
                d.get("selected", ""), d.get("deal", ""), d.get("order_time", ""), d.get("list_steps", "[0,0,0,0,0,0]"),
                d.get("links", ""), json.dumps(d["local"], ensure_ascii=False) if d.get("local") else "",
            ),
        )
        for q in d.get("quotes", []):
            conn.execute(
                """INSERT INTO quotes(demand_id,sup,stock,price,valid,lead,chosen,push,before_price,after_price,created_at,created_by)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (d["id"], q[0], q[1], q[2], q[3], q[4], q[5], q[6], q[7], q[8], q[9], d["owner"]),
            )
        add_log(conn, "demand", d["id"], d["owner"], "登记需求")
        if d.get("attachment"):
            name, content = d["attachment"]
            folder = ATTACH_DIR / d["id"]
            folder.mkdir(parents=True, exist_ok=True)
            stored = "demo-" + name
            path = folder / stored
            data = content.encode("utf-8")
            path.write_bytes(data)
            rel = str(path.relative_to(ROOT))
            conn.execute(
                """INSERT INTO attachments(demand_id,filename,stored_name,storage_path,size,uploaded_by,uploaded_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (d["id"], name, stored, rel, len(data), d["owner"], d["time"]),
            )
            add_log(conn, "demand", d["id"], d["owner"], "上传清单附件 " + name)

    abnormals = [
        ("DD20261220031", "2026-12-20", "中煤专区", "某能源公司", "得力", "物流延迟", "承诺3日达，实际第6日仍未签收。", "采购联系人 张*", "协调物流补发并跟进签收", "处理中", "否", "", "运营-王倩"),
        ("DD20261216009", "2026-12-16", "福利专区", "某集团工会", "京东", "商品质量", "到货商品破损，采购人要求换货。", "采购联系人 刘*", "供应商补发，原件退回", "已闭环", "否", "2026-12-19", "运营-李娜"),
        ("DD20261212004", "2026-12-12", "中煤专区", "某矿区", "苏宁", "错发漏发", "订单少发2件，多次沟通未解决。", "采购联系人 周*", "升级至供应商对接人继续跟进", "已升级", "是", "", "运营-赵磊"),
    ]
    for a in abnormals:
        conn.execute(
            """INSERT INTO abnormals(id,date,zone,buyer,sup,cat,detail,contact,plan,status,up,done,owner,last_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (*a, a[-1]),
        )
        add_log(conn, "abnormal", a[0], a[-1], "登记异常订单")

    issues = [
        ("WT-001", "得力", "DD20261220031", "同一商品连续出现发货延迟。", "要求供应商给出发货时效承诺并按周核对。", "3个工作日内回复，承诺次日发货", "是", "整改中", "运营-王倩"),
        ("WT-002", "京东", "DD20261216009", "包装防护不足导致破损。", "更换外包装并抽查到货。", "5个工作日内完成包装整改", "否", "已完成", "运营-李娜"),
        ("WT-003", "苏宁", "", "合同签署进度滞后，影响上架。", "跟进合同签署节点。", "本周内完成签署", "否", "整改中", "运营-赵磊"),
    ]
    for it in issues:
        conn.execute(
            """INSERT INTO issues(id,sup,order_id,detail,plan,sla,repeat,status,owner,last_by)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (*it, it[-1]),
        )
        add_log(conn, "issue", it[0], it[-1], "登记电商问题点")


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

    def do_GET(self):
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        if path.startswith("/api/"):
            self.handle_api("GET", path, parsed)
            return
        self.serve_static(path)

    def do_POST(self):
        parsed = urlparse(self.path)
        self.handle_api("POST", unquote(parsed.path), parsed)

    def do_PUT(self):
        parsed = urlparse(self.path)
        self.handle_api("PUT", unquote(parsed.path), parsed)

    def do_DELETE(self):
        parsed = urlparse(self.path)
        self.handle_api("DELETE", unquote(parsed.path), parsed)

    def serve_static(self, path: str):
        if path in ("", "/"):
            path = "/index.html"
        rel = path.lstrip("/")
        target = (STATIC / rel).resolve()
        if not str(target).startswith(str(STATIC.resolve())) or not target.is_file():
            self.send_error(404, "Not Found")
            return
        data = target.read_bytes()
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

        if path == "/api/bootstrap" and method == "GET":
            return self.api_bootstrap(conn, user)
        if path == "/api/demands" and method == "POST":
            return self.api_create_demand(conn, user)
        if path == "/api/abnormals" and method == "POST":
            return self.api_create_abnormal(conn, user)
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
        cookie = f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age={SESSION_DAYS*86400}"
        self.send_json({"ok": True, "user": row_user(row)}, extra_headers=[("Set-Cookie", cookie)])

    def api_logout(self, conn):
        token = self.cookie_token()
        if token:
            conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        cookie = f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
        self.send_json({"ok": True}, extra_headers=[("Set-Cookie", cookie)])

    def api_bootstrap(self, conn, user):
        demands = [demand_dict(conn, r) for r in conn.execute("SELECT * FROM demands ORDER BY time DESC, id DESC")]
        abnormals = [abnormal_dict(conn, r) for r in conn.execute("SELECT * FROM abnormals ORDER BY date DESC, id DESC")]
        issues = [issue_dict(conn, r) for r in conn.execute("SELECT * FROM issues ORDER BY id DESC")]
        self.send_json({"ok": True, "user": row_user(user), "demands": demands, "abnormals": abnormals, "issues": issues})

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
        return {
            "type": typ,
            "zone": str(data.get("zone") or "").strip(),
            "category": str(data.get("category") or "").strip(),
            "goods": goods,
            "qty": str(data.get("qty") or "").strip(),
            "budget": str(data.get("budget") or "").strip(),
            "due": str(data.get("due") or "").strip(),
            "unit": str(data.get("unit") or "").strip(),
            "real": str(data.get("real") or "真实需求").strip() or "真实需求",
            "urgency": str(data.get("urgency") or "普通").strip() or "普通",
            "origin": str(data.get("origin") or "").strip(),
            "before": str(data.get("before") or "").strip(),
            "after": str(data.get("after") or "").strip(),
        }

    def api_create_demand(self, conn, user):
        data = self.read_json()
        fields = self.demand_fields(data)
        demand_id = next_id(conn, "demands", "XQ")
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
        fields = self.demand_fields(self.read_json())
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
                path = ROOT / a["storage_path"]
                if path.is_file():
                    path.unlink()
            conn.execute("DELETE FROM attachments WHERE demand_id=?", (demand_id,))
        add_log(conn, "demand", demand_id, user["label"], "编辑主单")
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        self.send_json({"ok": True, "demand": demand_dict(conn, row)})

    def api_add_quote(self, conn, user, demand_id):
        row = conn.execute("SELECT * FROM demands WHERE id=?", (demand_id,)).fetchone()
        if not row:
            return self.send_error_json("需求单不存在", 404)
        if row["type"] == "本地供应商增品":
            raise ValueError("本地供应商增品请登记本地供应商信息")
        data = self.read_json()
        sup = str(data.get("sup") or "").strip() or "未填写供应商"
        stock = str(data.get("stock") or "有货")
        conn.execute(
            """INSERT INTO quotes(demand_id,sup,stock,price,valid,lead,chosen,push,before_price,after_price,created_at,created_by)
               VALUES (?,?,?,?,?,?,0,?,?,?,?,?)""",
            (
                demand_id, sup, stock, str(data.get("price") or ""), str(data.get("valid") or ""),
                str(data.get("lead") or ""), 1 if str(data.get("push") or "否") == "是" else 0,
                str(data.get("before") or ""), str(data.get("after") or ""), now_text(), user["label"],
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
        deal = str(data.get("deal") or "").strip()
        order_time = str(data.get("orderTime") or "").strip() or now_text()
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
            "market": str(data.get("market") or "").strip(),
            "sale": str(data.get("sale") or "").strip(),
            "check": str(data.get("check") or "").strip(),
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
            rel = str(path.relative_to(ROOT))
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
        path = (ROOT / att["storage_path"]).resolve()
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
        path = ROOT / att["storage_path"]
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
                str(data.get("date") or today_text()),
                str(data.get("zone") or ""),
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
        if status == "已闭环" and not done:
            done = today_text()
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


def main():
    init_db()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"阳光优采询价增品业务管理已启动：http://127.0.0.1:{PORT}")
    print(f"数据文件：{DB_PATH}")
    print(f"附件目录：{ATTACH_DIR}")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
