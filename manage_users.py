#!/usr/bin/env python3
"""Create operator accounts or reset a password. Passwords are read from the terminal or stdin, never stored in the repository."""

from __future__ import annotations

import argparse
import getpass
import secrets
import sys
from pathlib import Path

import server

OPERATORS = (
    ("wuyufei", "吴宇飞", "运营-吴宇飞"),
    ("zhuxiaoye", "朱晓野", "运营-朱晓野"),
    ("zhangqiyao", "张琪瑶", "运营-张琪瑶"),
)
PASSWORD_FILE = server.DATA / "initial-passwords.txt"


def read_password(prompt: str) -> str:
    if sys.stdin.isatty():
        first = getpass.getpass(prompt)
        second = getpass.getpass("再输入一次：")
        if first != second:
            raise SystemExit("两次输入不一致")
        password = first
    else:
        # cmd's "echo 密码 | python ..." passes the space before the bar as part of the line.
        password = sys.stdin.readline().rstrip()
    if len(password) < 8:
        raise SystemExit("密码至少 8 位")
    return password


def upsert_user(conn, account: str, name: str, label: str, password: str) -> None:
    salt, digest = server.hash_password(password)
    row = conn.execute("SELECT id FROM users WHERE account=?", (account,)).fetchone()
    if row:
        conn.execute(
            "UPDATE users SET salt=?, password_hash=?, name=?, label=? WHERE account=?",
            (salt, digest, name, label, account),
        )
        conn.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
    else:
        conn.execute(
            "INSERT INTO users(account, salt, password_hash, name, label) VALUES (?,?,?,?,?)",
            (account, salt, digest, name, label),
        )


def ensure_operators(write_file: bool) -> None:
    server.init_db()
    conn = server.connect()
    created = []
    try:
        for account, name, label in OPERATORS:
            exists = conn.execute("SELECT id FROM users WHERE account=?", (account,)).fetchone()
            if exists:
                continue
            password = secrets.token_urlsafe(9)
            upsert_user(conn, account, name, label, password)
            created.append((account, password))
        conn.commit()
    finally:
        conn.close()
    if not created:
        print("三个运营账号都已存在。如需改密码，使用 set-password。")
        return
    lines = ["初始密码只保存在本机，不要提交到仓库。记录后请删除本文件。", ""]
    for account, password in created:
        lines.append(f"{account} {password}")
    text = "\n".join(lines) + "\n"
    if write_file:
        server.DATA.mkdir(parents=True, exist_ok=True)
        PASSWORD_FILE.write_text(text, encoding="utf-8")
        PASSWORD_FILE.chmod(0o600)
        print(f"已创建 {len(created)} 个账号。初始密码写在 {PASSWORD_FILE} ，请立即另行保存后删除该文件。")
    else:
        print(text, end="")


def set_password(account: str) -> None:
    server.init_db()
    password = read_password(f"为 {account} 设置新密码：")
    conn = server.connect()
    try:
        row = conn.execute("SELECT name, label FROM users WHERE account=?", (account,)).fetchone()
        if not row:
            known = {a: (n, l) for a, n, l in OPERATORS}
            if account not in known:
                raise SystemExit("账号不存在")
            name, label = known[account]
        else:
            name, label = row["name"], row["label"]
        upsert_user(conn, account, name, label, password)
        conn.commit()
    finally:
        conn.close()
    print(f"已更新 {account} 的密码。")


def main() -> None:
    server.setup_output()
    parser = argparse.ArgumentParser(description="运营账号和密码")
    sub = parser.add_subparsers(dest="cmd", required=True)
    ensure = sub.add_parser("ensure-operators", help="若三个运营账号不存在则创建，并写出初始密码文件")
    ensure.add_argument("--print", action="store_true", help="把初始密码打印到终端，不写文件")
    reset = sub.add_parser("set-password", help="重设一个账号的密码，密码从终端或标准输入读取")
    reset.add_argument("account")
    args = parser.parse_args()
    if args.cmd == "ensure-operators":
        ensure_operators(write_file=not args.print)
    elif args.cmd == "set-password":
        set_password(args.account)


if __name__ == "__main__":
    main()
