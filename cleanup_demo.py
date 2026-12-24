#!/usr/bin/env python3
"""One-time removal of the former demo operators and the records they produced.

Back up the data directory before running. This command does not run on server start.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

import server

DEMO_ACCOUNTS = ("wangqian", "lina", "zhaolei")
DEMO_LABELS = ("运营-王倩", "运营-李娜", "运营-赵磊")


def main() -> None:
    server.setup_output()
    parser = argparse.ArgumentParser(description="清除演示账号和演示记录。执行前请先备份 data 目录。")
    parser.add_argument("--i-backed-up", action="store_true", help="确认已经备份 data 目录")
    args = parser.parse_args()
    if not args.i_backed_up:
        raise SystemExit("请先备份 data 目录，然后加上 --i-backed-up 再执行。")
    if not server.DB_PATH.exists():
        raise SystemExit("还没有数据文件，无需清理。")

    server.init_db()
    conn = server.connect()
    try:
        labels = DEMO_LABELS
        demand_ids = [
            r["id"]
            for r in conn.execute(
                f"SELECT id FROM demands WHERE owner IN ({','.join('?'*len(labels))}) OR getter IN ({','.join('?'*len(labels))})",
                labels + labels,
            )
        ]
        for demand_id in demand_ids:
            folder = server.ATTACH_DIR / demand_id
            if folder.exists():
                shutil.rmtree(folder)
            conn.execute("DELETE FROM attachments WHERE demand_id=?", (demand_id,))
            conn.execute("DELETE FROM quotes WHERE demand_id=?", (demand_id,))
            conn.execute("DELETE FROM logs WHERE kind='demand' AND rec_id=?", (demand_id,))
            conn.execute("DELETE FROM demands WHERE id=?", (demand_id,))

        abnormal_ids = [
            r["id"]
            for r in conn.execute(
                f"SELECT id FROM abnormals WHERE owner IN ({','.join('?'*len(labels))})",
                labels,
            )
        ]
        for rec_id in abnormal_ids:
            conn.execute("DELETE FROM logs WHERE kind='abnormal' AND rec_id=?", (rec_id,))
            conn.execute("DELETE FROM abnormals WHERE id=?", (rec_id,))

        issue_ids = [
            r["id"]
            for r in conn.execute(
                f"SELECT id FROM issues WHERE owner IN ({','.join('?'*len(labels))})",
                labels,
            )
        ]
        for rec_id in issue_ids:
            conn.execute("DELETE FROM logs WHERE kind='issue' AND rec_id=?", (rec_id,))
            conn.execute("DELETE FROM issues WHERE id=?", (rec_id,))

        user_ids = [
            r["id"]
            for r in conn.execute(
                f"SELECT id FROM users WHERE account IN ({','.join('?'*len(DEMO_ACCOUNTS))})",
                DEMO_ACCOUNTS,
            )
        ]
        for user_id in user_ids:
            conn.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        conn.execute(
            f"DELETE FROM users WHERE account IN ({','.join('?'*len(DEMO_ACCOUNTS))})",
            DEMO_ACCOUNTS,
        )
        conn.commit()
    finally:
        conn.close()
    print(
        f"已清除演示账号 {len(DEMO_ACCOUNTS)} 个，需求 {len(demand_ids)} 条，"
        f"异常订单 {len(abnormal_ids)} 条，问题点 {len(issue_ids)} 条。"
    )


if __name__ == "__main__":
    main()
