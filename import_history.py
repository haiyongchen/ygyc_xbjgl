#!/usr/bin/env python3
"""Import historical rows that map cleanly onto one demand ticket, one quote row, 异常订单 or 电商问题点.

Spreadsheet paths are given at run time. The command does not copy the workbooks into the repository.
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path

import server
from xlsx_read import read_xlsx

ZONES = json.loads((server.ROOT / "zones.json").read_text(encoding="utf-8"))
ZONE_NAMES = {z["name"] for z in ZONES["zones"]}
ALIASES = ZONES["aliases"]
NUMBER = re.compile(r"^\d+(?:\.\d+)?$")
GETTER_LABEL = {
    "张琪瑶": "运营-张琪瑶",
    "朱晓野": "运营-朱晓野",
    "吴宇飞": "运营-吴宇飞",
}
EXAMPLE_MARKERS = ("需求清单A", "需求清单B", "xxxxx", "测试订单")
OUT_OF_SCOPE = {
    "发货": "发货不在本期范围",
    "合同、结算、发票": "合同、结算、发票不在本期范围",
}


def cell(row, idx):
    if idx >= len(row) or row[idx] is None:
        return ""
    value = row[idx]
    if isinstance(value, datetime):
        return value
    return str(value).strip()


def text(row, idx) -> str:
    value = cell(row, idx)
    if isinstance(value, datetime):
        if value.hour or value.minute or value.second:
            return value.strftime("%Y-%m-%d %H:%M")
        return value.strftime("%Y-%m-%d")
    return str(value).strip()


def is_blank_row(row) -> bool:
    return not any(text(row, i) for i in range(len(row)))


def normalize_zone(raw: str) -> tuple[str, str]:
    raw = (raw or "").strip()
    if not raw:
        return "", "empty"
    if raw in ZONE_NAMES:
        return raw, "exact"
    if raw in ALIASES:
        return ALIASES[raw], "alias"
    return raw, "kept"


def parse_when(value) -> tuple[str, str]:
    """Return (stored, status). status is ok, date_only, empty, or bad."""
    if isinstance(value, datetime):
        if value.hour or value.minute:
            return value.strftime("%Y-%m-%d %H:%M"), "ok"
        return value.strftime("%Y-%m-%d"), "date_only"
    raw = str(value or "").strip()
    if not raw:
        return "", "empty"
    raw = raw.replace("：", ":").replace("/", "-")
    raw = re.sub(r"\s+", " ", raw)
    for fmt, kind in (
        ("%Y-%m-%d %H:%M:%S", "ok"),
        ("%Y-%m-%d %H:%M", "ok"),
        ("%Y-%m-%d", "date_only"),
        ("%Y-%m-%d %H:%M", "ok"),
    ):
        try:
            dt = datetime.strptime(raw[:19] if fmt.endswith("%S") else raw, fmt)
            if kind == "ok" and (dt.hour or dt.minute or fmt.endswith("%S") or ":" in raw):
                if dt.hour == 0 and dt.minute == 0 and raw.endswith("00:00:00"):
                    return dt.strftime("%Y-%m-%d"), "date_only"
                return dt.strftime("%Y-%m-%d %H:%M"), "ok"
            return dt.strftime("%Y-%m-%d"), "date_only"
        except ValueError:
            continue
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:\s+(\d{1,2}):(\d{2}))?", raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            dt = datetime(y, mo, d, int(m.group(4) or 0), int(m.group(5) or 0))
        except ValueError:
            return "", "bad"
        if m.group(4) is None:
            return dt.strftime("%Y-%m-%d"), "date_only"
        return dt.strftime("%Y-%m-%d %H:%M"), "ok"
    return "", "bad"


def pure_number(value) -> str | None:
    if isinstance(value, datetime):
        return None
    raw = str(value or "").strip().replace(",", "")
    if not raw:
        return ""
    if NUMBER.match(raw):
        return raw
    return None


def looks_example(*parts: str) -> bool:
    blob = " ".join(parts)
    return any(mark in blob for mark in EXAMPLE_MARKERS)


def getter_label(name: str) -> str:
    name = (name or "").strip()
    return GETTER_LABEL.get(name, name or "历史导入")


def ensure_source_column(conn) -> None:
    for table in ("demands", "abnormals", "issues"):
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if "source_key" not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN source_key TEXT NOT NULL DEFAULT ''")


def already(conn, table, key) -> bool:
    return conn.execute(f"SELECT 1 FROM {table} WHERE source_key=?", (key,)).fetchone() is not None


class Report:
    def __init__(self):
        self.tabs = {}
        self.aliases = {}
        self.kept_zones = {}

    def tab(self, file, name):
        key = f"{file} / {name}"
        self.tabs.setdefault(key, {"looked": 0, "entered": 0, "skipped": 0, "reasons": {}})
        return self.tabs[key]

    def skip(self, file, name, reason, n=1):
        tab = self.tab(file, name)
        tab["skipped"] += n
        tab["reasons"][reason] = tab["reasons"].get(reason, 0) + n

    def enter(self, file, name, n=1):
        self.tab(file, name)["entered"] += n

    def looked(self, file, name, n=1):
        self.tab(file, name)["looked"] += n

    def zone(self, raw, stored, how):
        if how == "alias":
            self.aliases[raw] = stored
        elif how == "kept" and raw:
            self.kept_zones[raw] = self.kept_zones.get(raw, 0) + 1


def insert_demand(conn, rec, quotes):
    demand_id = server.next_id(conn, "demands", "XQ")
    # next_id uses today; historical ids stay unique via source_key. Keep generated ids.
    conn.execute(
        """INSERT INTO demands(
            id,time,zone,unit,getter,owner,last_by,real,budget,goods,qty,type,urgency,due,status,category,
            origin,before_price,after_price,feedback,selected,deal,order_time,list_steps,links,local_json,source_key
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            demand_id, rec["time"], rec["zone"], rec.get("unit", ""), rec["getter"], rec["owner"], rec["owner"],
            rec.get("real", ""), rec.get("budget", ""), rec["goods"], rec.get("qty", ""), rec["type"],
            rec.get("urgency", "普通"), rec.get("due", ""), rec.get("status", "已登记"), rec.get("category", ""),
            rec.get("origin", ""), rec.get("before", ""), rec.get("after", ""), rec.get("feedback", ""),
            rec.get("selected", ""), rec.get("deal", ""), rec.get("order_time", ""), "[0,0,0,0,0,0]", "",
            rec.get("local_json", ""), rec["source_key"],
        ),
    )
    for q in quotes:
        conn.execute(
            """INSERT INTO quotes(demand_id,sup,stock,price,valid,lead,chosen,push,before_price,after_price,created_at,created_by)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                demand_id, q.get("sup", ""), q.get("stock", ""), q.get("price", ""), q.get("valid", ""),
                q.get("lead", ""), 1 if q.get("chosen") else 0, 1 if q.get("push") else 0,
                q.get("before", ""), q.get("after", ""), q.get("created_at") or rec["time"], rec["owner"],
            ),
        )
    server.add_log(conn, "demand", demand_id, rec["owner"], "历史数据导入")
    return demand_id


def group_blocks(rows, start_test):
    blocks = []
    current = None
    for idx, row in rows:
        if start_test(row):
            if current:
                blocks.append(current)
            current = {"head": (idx, row), "rows": [(idx, row)]}
        elif current:
            current["rows"].append((idx, row))
    if current:
        blocks.append(current)
    return blocks


def import_new(conn, path: Path, report: Report) -> None:
    book = read_xlsx(path)
    file = path.name

    # 同参
    name = next(s for s in book if "同参" in s)
    rows = [(i, r) for i, r in enumerate(book[name], 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    blocks = group_blocks(rows, lambda r: bool(text(r, 0) or text(r, 3)))
    consumed = set()
    for block in blocks:
        head_i, head = block["head"]
        goods = text(head, 3)
        if looks_example(goods, text(head, 1)):
            report.skip(file, name, "示例行，不作为业务数据", len(block["rows"]))
            consumed.update(i for i, _ in block["rows"])
            continue
        when, when_st = parse_when(cell(head, 0))
        if when_st == "bad" or not when:
            report.skip(file, name, "登记日期无法可靠识别", len(block["rows"]))
            consumed.update(i for i, _ in block["rows"])
            continue
        before = pure_number(cell(head, 8))
        after = pure_number(cell(head, 9))
        qty = pure_number(cell(head, 4))
        if before is None or after is None or qty is None:
            report.skip(file, name, "数量或报价含有非数字内容", len(block["rows"]))
            consumed.update(i for i, _ in block["rows"])
            continue
        if not goods or not text(head, 5):
            report.skip(file, name, "缺少商品或原供应商", len(block["rows"]))
            consumed.update(i for i, _ in block["rows"])
            continue
        zone, how = normalize_zone(text(head, 1))
        report.zone(text(head, 1), zone, how)
        quotes = []
        dirty = False
        for _, row in block["rows"]:
            sup = text(row, 7)
            if not sup:
                continue
            # continuation rows in this sheet do not repeat before/after
            q_before = pure_number(cell(row, 8))
            q_after = pure_number(cell(row, 9))
            if q_before is None or q_after is None:
                dirty = True
                break
            price = q_after or q_before
            stock = "无货" if text(row, 11) == "未报价" and not price else "有货"
            if text(row, 11) == "未报价":
                price = ""
                stock = "无货"
            quotes.append({
                "sup": sup, "stock": stock, "price": price if stock == "有货" else "",
                "before": q_before, "after": q_after, "chosen": text(row, 11) in ("已下单", "已选定"),
                "created_at": when,
            })
        if dirty or not quotes:
            report.skip(file, name, "报价无法可靠落成数字，或没有供应商", len(block["rows"]))
            consumed.update(i for i, _ in block["rows"])
            continue
        key = f"new:{name}:{head_i}"
        if already(conn, "demands", key):
            report.skip(file, name, "此前已导入", len(block["rows"]))
            consumed.update(i for i, _ in block["rows"])
            continue
        status = {"已下单": "已下单", "已报价": "报价中", "未报价": "已登记"}.get(text(head, 11), "已登记")
        owner = getter_label(text(head, 6))
        insert_demand(conn, {
            "time": when, "zone": zone, "unit": text(head, 2), "getter": owner, "owner": owner,
            "goods": goods, "qty": qty, "type": "同参议价", "origin": text(head, 5),
            "before": before, "after": after, "status": status, "source_key": key,
            "selected": next((q["sup"] for q in quotes if q["chosen"]), ""),
        }, quotes)
        report.enter(file, name, len(block["rows"]))
        consumed.update(i for i, _ in block["rows"])
    leftover = [i for i, _ in rows if i not in consumed]
    if leftover:
        report.skip(file, name, "不能归入一张需求单", len(leftover))

    # 增参单个
    name = next(s for s in book if "单个" in s)
    rows = [(i, r) for i, r in enumerate(book[name], 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    blocks = group_blocks(rows, lambda r: bool(text(r, 0) or text(r, 3)))
    for block in blocks:
        head_i, head = block["head"]
        goods = text(head, 3)
        if looks_example(goods):
            report.skip(file, name, "示例行，不作为业务数据", len(block["rows"]))
            continue
        when, when_st = parse_when(cell(head, 0))
        if not when or when_st == "bad":
            report.skip(file, name, "登记时间无法可靠识别", len(block["rows"]))
            continue
        qty = pure_number(cell(head, 4))
        budget_raw = text(head, 5)
        budget = "" if budget_raw in ("", "暂无", "无") else pure_number(cell(head, 5))
        if qty is None or budget is None:
            report.skip(file, name, "数量或预算不是可保存的数字", len(block["rows"]))
            continue
        if not goods:
            report.skip(file, name, "缺少商品", len(block["rows"]))
            continue
        quotes = []
        dirty = False
        selected = ""
        for _, row in block["rows"]:
            sup = text(row, 8)
            if not sup:
                continue
            price_raw = text(row, 10)
            stock_raw = text(row, 9)
            if price_raw in ("", "/", "未报价", "—", "-"):
                price = ""
            else:
                price = pure_number(cell(row, 10))
                if price is None:
                    dirty = True
                    break
            if stock_raw in ("有货", "无货"):
                stock = stock_raw
            elif stock_raw in ("", "未报价", "/"):
                stock = "无货" if price_raw in ("未报价",) else ""
            else:
                dirty = True
                break
            chosen = text(row, 14) == "是"
            if chosen:
                selected = sup
            quotes.append({
                "sup": sup, "stock": stock or ("有货" if price else ""), "price": price or "",
                "valid": "" if text(row, 12) in ("/", "—", "-") else text(row, 12),
                "lead": "" if text(row, 13) in ("/", "—", "-") else text(row, 13),
                "chosen": chosen, "push": text(row, 15) == "是", "created_at": when,
            })
        if dirty:
            report.skip(file, name, "报价含有文字或无法落成单一数字", len(block["rows"]))
            continue
        order_time, order_st = parse_when(cell(head, 17))
        if text(head, 17) and order_st == "bad":
            report.skip(file, name, "下单时间无法可靠识别", len(block["rows"]))
            continue
        zone, how = normalize_zone(text(head, 1))
        report.zone(text(head, 1), zone, how)
        key = f"new:{name}:{head_i}"
        if already(conn, "demands", key):
            report.skip(file, name, "此前已导入", len(block["rows"]))
            continue
        progress = text(head, 18)
        status = {"已完结": "已完成", "已下单": "已下单", "已报价": "报价中"}.get(progress, "报价中" if quotes else "已登记")
        owner = getter_label(text(head, 6))
        real = text(head, 7)
        insert_demand(conn, {
            "time": when, "zone": zone, "unit": text(head, 2), "getter": owner, "owner": owner,
            "real": real, "budget": budget or "", "goods": goods, "qty": qty or "", "type": "增参单个",
            "status": status, "feedback": "" if text(head, 16) in ("/",) else text(head, 16),
            "selected": selected, "order_time": order_time, "source_key": key,
        }, quotes)
        report.enter(file, name, len(block["rows"]))

    # 增参清单 — examples only in this export
    name = next(s for s in book if "清单" in s)
    rows = [(i, r) for i, r in enumerate(book[name], 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    report.skip(file, name, "需求清单A、需求清单B为示例，不导入", len(rows))

    # 异常
    name = next(s for s in book if "异常" in s)
    rows = [(i, r) for i, r in enumerate(book[name], 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    for i, row in rows:
        order_id = text(row, 0).replace("\u2005", "").strip()
        if looks_example(order_id, text(row, 6)):
            report.skip(file, name, "订单编号是示例或占位，不导入")
            continue
        if not order_id or not text(row, 4) or not text(row, 6):
            report.skip(file, name, "缺少订单编号、供应商或问题详情")
            continue
        when, st = parse_when(cell(row, 1))
        if not when or st == "bad":
            report.skip(file, name, "下单日期无法可靠识别")
            continue
        done, done_st = parse_when(cell(row, 13))
        if text(row, 13) and done_st == "bad":
            report.skip(file, name, "完结日期无法可靠识别")
            continue
        zone, how = normalize_zone(text(row, 2))
        report.zone(text(row, 2), zone, how)
        key = f"new:{name}:{order_id}"
        if already(conn, "abnormals", key) or conn.execute("SELECT 1 FROM abnormals WHERE id=?", (order_id,)).fetchone():
            report.skip(file, name, "此前已导入或订单编号已存在")
            continue
        status = text(row, 11) or ""
        if status not in ("处理中", "已闭环", "已升级", ""):
            report.skip(file, name, "处理状态无法对应")
            continue
        plan = text(row, 10) or text(row, 14)
        conn.execute(
            """INSERT INTO abnormals(id,date,zone,buyer,sup,cat,detail,contact,plan,status,up,done,owner,last_by,source_key)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                order_id, when, zone, text(row, 3), text(row, 4), text(row, 5), text(row, 6),
                text(row, 8), plan, status or "处理中", text(row, 12) if text(row, 12) in ("是", "否") else "",
                done, "历史导入", "历史导入", key,
            ),
        )
        server.add_log(conn, "abnormal", order_id, "历史导入", "历史数据导入")
        report.enter(file, name)

    # 问题点
    name = next(s for s in book if "问题点" in s)
    rows = [(i, r) for i, r in enumerate(book[name], 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    for i, row in rows:
        if not text(row, 1) or not text(row, 2):
            report.skip(file, name, "缺少供应商或问题详情")
            continue
        key = f"new:{name}:{i}"
        if already(conn, "issues", key):
            report.skip(file, name, "此前已导入")
            continue
        rec_id = server.next_issue_id(conn)
        repeat = text(row, 6) if text(row, 6) in ("是", "否") else ""
        conn.execute(
            """INSERT INTO issues(id,sup,order_id,detail,plan,sla,repeat,status,owner,last_by,source_key)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                rec_id, text(row, 1), text(row, 0), text(row, 2), text(row, 3), text(row, 4),
                repeat, "", "历史导入", "历史导入", key,
            ),
        )
        server.add_log(conn, "issue", rec_id, "历史导入", "历史数据导入")
        report.enter(file, name)


def import_old(conn, path: Path, report: Report) -> None:
    book = read_xlsx(path)
    file = path.name

    name = "同参商品"
    rows = [(i, r) for i, r in enumerate(book.get(name, []), 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    report.skip(file, name, "日期缺少年份，且没有调价前、调价后报价，不能可靠落成同参议价单", len(rows))

    name = "电商增参商品"
    raw_rows = book.get(name, [])
    rows = [(i, r) for i, r in enumerate(raw_rows, 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    blocks = group_blocks(rows, lambda r: bool(text(r, 0) or text(r, 1) or text(r, 2)))
    for block in blocks:
        head_i, head = block["head"]
        goods = text(head, 1)
        if looks_example(goods, text(head, 2)):
            report.skip(file, name, "示例或测试内容", len(block["rows"]))
            continue
        when, st = parse_when(cell(head, 0) if not isinstance(cell(head, 0), datetime) else cell(head, 0))
        # cell() returns datetime objects unchanged only if we special-case; text() already formats.
        if isinstance(head[0] if head else "", datetime):
            when, st = parse_when(head[0])
        else:
            when, st = parse_when(text(head, 0))
        if not goods:
            report.skip(file, name, "缺少商品", len(block["rows"]))
            continue
        if not when or st == "bad":
            report.skip(file, name, "询品时间无法可靠识别", len(block["rows"]))
            continue
        quotes = []
        dirty = False
        selected = ""
        for _, row in block["rows"]:
            sup = text(row, 3)
            quote_raw = text(row, 4)
            if not sup and not quote_raw:
                continue
            if not sup:
                dirty = True
                break
            if quote_raw in ("", "无货", "无", "未报价", "—", "-"):
                price = ""
                stock = "无货" if quote_raw in ("无货", "无", "未报价") else ""
            else:
                price = pure_number(quote_raw)
                if price is None:
                    dirty = True
                    break
                stock = "有货"
            chosen = text(row, 11) in ("是", "选定")
            if chosen:
                selected = sup
            quotes.append({
                "sup": sup, "stock": stock, "price": price or "", "push": text(row, 6) == "是",
                "chosen": chosen, "created_at": when,
            })
        if dirty:
            report.skip(file, name, "报价含有活动价、单位或其他文字，不能改写成单一数字", len(block["rows"]))
            continue
        zone_raw = text(head, 2)
        zone, how = normalize_zone(zone_raw)
        report.zone(zone_raw, zone, how)
        key = f"old:{name}:{head_i}"
        if already(conn, "demands", key):
            report.skip(file, name, "此前已导入", len(block["rows"]))
            continue
        order_time = ""
        if text(head, 12):
            order_time, ost = parse_when(head[12] if isinstance(head[12], datetime) else text(head, 12))
            if ost == "bad":
                report.skip(file, name, "下单时间无法可靠识别", len(block["rows"]))
                continue
        status = "已下单" if order_time else ("已选定" if selected else ("报价中" if quotes else "已登记"))
        insert_demand(conn, {
            "time": when, "zone": zone, "unit": "", "getter": "历史导入", "owner": "历史导入",
            "goods": goods, "qty": "", "type": "增参单个", "status": status,
            "selected": selected, "order_time": order_time, "source_key": key,
        }, quotes)
        report.enter(file, name, len(block["rows"]))

    name = "本地供应商增参商品"
    rows = [(i, r) for i, r in enumerate(book.get(name, []), 1) if i > 2 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    for i, row in rows:
        supplier = text(row, 2)
        goods = text(row, 4)
        if not supplier or not goods or supplier.startswith("本地供应商"):
            report.skip(file, name, "缺少供应商或商品，或是填写说明")
            continue
        market = pure_number(cell(row, 8))
        sale = pure_number(cell(row, 9))
        check = pure_number(cell(row, 10))
        if market is None or sale is None or check is None:
            report.skip(file, name, "市场报价、销售定价或核比价格含有单位或文字")
            continue
        if not sale:
            report.skip(file, name, "销售定价为空，不能当作已报价记录")
            continue
        when, st = parse_when(row[0] if row and isinstance(row[0], datetime) else text(row, 0))
        if not when or st == "bad":
            report.skip(file, name, "时间批次无法可靠识别")
            continue
        key = f"old:{name}:{i}"
        if already(conn, "demands", key):
            report.skip(file, name, "此前已导入")
            continue
        ordered = "是" if text(row, 13) == "是" else "否"
        local = {
            "sup": supplier, "etype": text(row, 3), "brand": " / ".join(x for x in (text(row, 5), text(row, 6)) if x),
            "market": market or "", "sale": sale, "check": check or "", "ordered": ordered,
        }
        insert_demand(conn, {
            "time": when, "zone": "", "unit": "", "getter": "历史导入", "owner": "历史导入",
            "goods": goods, "qty": "", "type": "本地供应商增品",
            "status": "已下单" if ordered == "是" else "报价中",
            "selected": supplier, "deal": sale if ordered == "是" else "",
            "local_json": json.dumps(local, ensure_ascii=False), "source_key": key,
        }, [])
        report.enter(file, name)

    name = "异常订单"
    rows = [(i, r) for i, r in enumerate(book.get(name, []), 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    for i, row in rows:
        order_id = text(row, 1).replace("\u2005", "").strip()
        if not order_id or not text(row, 2) or not text(row, 3):
            report.skip(file, name, "缺少订单编号、供应商或订单情况")
            continue
        if conn.execute("SELECT 1 FROM abnormals WHERE id=?", (order_id,)).fetchone():
            report.skip(file, name, "新表已有同一订单编号，保留新表记录")
            continue
        when, st = parse_when(row[0] if row and isinstance(row[0], datetime) else text(row, 0))
        if not when or st == "bad":
            report.skip(file, name, "下单时间无法可靠识别")
            continue
        follow = text(row, 8)
        status = "已闭环" if "处理完" in follow or "已处理完" in follow else "处理中"
        done = ""
        # 跟进里的“5-11，已处理完”缺少年份，不补年份，完结日期留空
        key = f"old:{name}:{order_id}"
        conn.execute(
            """INSERT INTO abnormals(id,date,zone,buyer,sup,cat,detail,contact,plan,status,up,done,owner,last_by,source_key)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                order_id, when, "", "", text(row, 2), "", text(row, 3), text(row, 5),
                text(row, 7), status, "", done, "历史导入", "历史导入", key,
            ),
        )
        server.add_log(conn, "abnormal", order_id, "历史导入", "历史数据导入")
        report.enter(file, name)

    name = "商品问题"
    rows = [(i, r) for i, r in enumerate(book.get(name, []), 1) if not is_blank_row(r)]
    report.looked(file, name, len(rows))
    for i, row in rows:
        detail, sup = text(row, 0), text(row, 1)
        if not detail or not sup:
            report.skip(file, name, "缺少问题详情或供应商")
            continue
        key = f"old:{name}:{i}"
        if already(conn, "issues", key):
            report.skip(file, name, "此前已导入")
            continue
        rec_id = server.next_issue_id(conn)
        conn.execute(
            """INSERT INTO issues(id,sup,order_id,detail,plan,sla,repeat,status,owner,last_by,source_key)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (rec_id, sup, "", detail, "", "", "", "", "历史导入", "历史导入", key),
        )
        server.add_log(conn, "issue", rec_id, "历史导入", "历史数据导入")
        report.enter(file, name)

    name = "得力合同签署"
    rows = [(i, r) for i, r in enumerate(book.get(name, []), 1) if i > 1 and not is_blank_row(r)]
    report.looked(file, name, len(rows))
    report.skip(file, name, "沟通日期缺少年份或写法不完整，不能可靠落成问题点", len(rows))

    for sheet, reason in OUT_OF_SCOPE.items():
        rows = [r for r in book.get(sheet, [])[1:] if not is_blank_row(r)]
        report.looked(file, sheet, len(rows))
        report.skip(file, sheet, reason, len(rows))


def main() -> None:
    server.setup_output()
    parser = argparse.ArgumentParser(description="从运行时给出的表格路径导入可可靠对应的历史记录")
    parser.add_argument("--old", required=True, help="旧表 xlsx 路径")
    parser.add_argument("--new", required=True, help="新表 xlsx 路径")
    parser.add_argument("--report", default="", help="可选，把统计写到这个路径")
    args = parser.parse_args()
    old, new = Path(args.old), Path(args.new)
    if not old.is_file() or not new.is_file():
        raise SystemExit("找不到指定的表格文件")
    server.init_db()
    conn = server.connect()
    report = Report()
    try:
        ensure_source_column(conn)
        import_new(conn, new, report)
        import_old(conn, old, report)
        conn.commit()
    finally:
        conn.close()
    payload = {"tabs": report.tabs, "aliases": report.aliases, "keptZones": report.kept_zones}
    text_out = json.dumps(payload, ensure_ascii=False, indent=2)
    print(text_out)
    if args.report:
        Path(args.report).write_text(text_out + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
