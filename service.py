#!/usr/bin/env python3
"""Start the service in the background, or stop the copy that was started here.

start.bat, stop.bat, start.sh and stop.sh call this file. Stopping goes by the
process recorded in data/server.pid and never by port number or program name.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.request

import server

PID_FILE = server.DATA / "server.pid"
LOG_FILE = server.DATA / "server.log"
START_WAIT = 20
STOP_WAIT = 10

if server.WINDOWS:
    import ctypes
    from ctypes import wintypes

    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _k32.OpenProcess.restype = wintypes.HANDLE
    _k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    _k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
    _k32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    _k32.TerminateProcess.argtypes = (wintypes.HANDLE, wintypes.UINT)
    _k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    _QUERY, _TERMINATE, _SYNCHRONIZE = 0x1000, 0x0001, 0x00100000
    _WAIT_TIMEOUT, _ACCESS_DENIED = 0x102, 5

    def _open(pid: int, access: int):
        handle = _k32.OpenProcess(access, False, pid)
        if not handle:
            return None, "denied" if ctypes.get_last_error() == _ACCESS_DENIED else "gone"
        return handle, ""

    def _mark(handle) -> str:
        """Creation time of a live process. A later process that reuses the number has another."""
        if _k32.WaitForSingleObject(handle, 0) != _WAIT_TIMEOUT:
            return "gone"
        times = [wintypes.FILETIME() for _ in range(4)]
        if not _k32.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return "gone"
        return str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)

    def process_mark(pid: int) -> str:
        handle, why = _open(pid, _QUERY | _SYNCHRONIZE)
        if not handle:
            return why
        try:
            return _mark(handle)
        finally:
            _k32.CloseHandle(handle)

    def end_process(pid: int, mark: str) -> str:
        handle, why = _open(pid, _QUERY | _SYNCHRONIZE | _TERMINATE)
        if not handle:
            return why
        try:
            if _mark(handle) != mark:
                return "gone"
            if not _k32.TerminateProcess(handle, 1):
                return "denied"
            _k32.WaitForSingleObject(handle, STOP_WAIT * 1000)
            return "stopped"
        finally:
            _k32.CloseHandle(handle)

    def spawn(command: list[str], log, env: dict) -> subprocess.Popen:
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        options = dict(cwd=server.ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        try:
            # Leave the job of the window that started us, so closing it does not end the service.
            return subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **options)
        except PermissionError:
            return subprocess.Popen(command, creationflags=flags, **options)

else:

    def process_mark(pid: int) -> str:
        """Start time of a live process. A later process that reuses the number has another."""
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return "gone"
        except PermissionError:
            return "denied"
        try:
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as f:
                fields = f.read().rsplit(")", 1)[1].split()
            if fields[0] == "Z":
                return "gone"
            with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
                return f"{f.read().strip()}:{fields[19]}"
        except (OSError, IndexError):
            pass
        found = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True)
        return found.stdout.strip() or "gone"

    def end_process(pid: int, mark: str) -> str:
        if process_mark(pid) != mark:
            return "gone"
        try:
            os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + STOP_WAIT
            while process_mark(pid) == mark:
                if time.monotonic() > deadline:
                    os.kill(pid, signal.SIGKILL)
                    deadline = time.monotonic() + STOP_WAIT
                time.sleep(0.2)
        except ProcessLookupError:
            pass
        except PermissionError:
            return "denied"
        return "stopped"

    def spawn(command: list[str], log, env: dict) -> subprocess.Popen:
        return subprocess.Popen(
            command, cwd=server.ROOT, env=env, stdin=subprocess.DEVNULL, stdout=log,
            stderr=subprocess.STDOUT, start_new_session=True,
        )


def read_record() -> dict | None:
    try:
        record = json.loads(PID_FILE.read_text(encoding="utf-8"))
        if isinstance(record["pid"], int) and isinstance(record["mark"], str):
            return record
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def local_host() -> str:
    return "127.0.0.1" if server.HOST in ("", "0.0.0.0", "::") else server.HOST


def lan_address() -> str:
    # Picks the address this machine uses to reach other machines. No packet is sent.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))
            return s.getsockname()[0]
    except OSError:
        return ""


def print_addresses(port: int) -> None:
    print(f"本机打开：{server.public_url(local_host(), port)}")
    if server.HOST in ("", "0.0.0.0"):
        lan = lan_address()
        if lan and not lan.startswith("127."):
            print(f"其他电脑打开：{server.public_url(lan, port)}")
        else:
            print(f"其他电脑打开：http://本机地址:{port}{server.home_path()}")
    print(f"日志文件：{LOG_FILE}")


def page_answers(port: int) -> bool:
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(server.public_url(local_host(), port), timeout=2) as res:
            return res.status == 200 and res.headers.get("Server", "").startswith("YGYC")
    except (OSError, ValueError):
        return False


def log_since(offset: int) -> str:
    try:
        with LOG_FILE.open("rb") as f:
            f.seek(offset)
            return f.read().decode("utf-8", "replace").strip()
    except OSError:
        return ""


def start() -> int:
    server.DATA.mkdir(parents=True, exist_ok=True)
    record = read_record()
    if record and process_mark(record["pid"]) == record["mark"]:
        print(f"服务已经在运行（进程号 {record['pid']}），没有再启动一份。")
        print_addresses(record.get("port", server.PORT))
        print("如需重启，先运行停止脚本，再运行启动脚本。")
        return 0

    server.open_server().server_close()

    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
    with LOG_FILE.open("ab") as log:
        offset = log.tell()
        child = spawn([sys.executable, str(server.ROOT / "server.py")], log, env)
    PID_FILE.write_text(
        json.dumps({"pid": child.pid, "mark": process_mark(child.pid), "port": server.PORT}) + "\n",
        encoding="utf-8",
    )

    deadline = time.monotonic() + START_WAIT
    while time.monotonic() < deadline:
        if child.poll() is not None:
            PID_FILE.unlink(missing_ok=True)
            print("服务没有启动成功。")
            print(log_since(offset) or f"原因见日志文件：{LOG_FILE}")
            return 1
        if page_answers(server.PORT):
            print(f"服务已在后台启动（进程号 {child.pid}），关闭这个窗口不影响服务。")
            print_addresses(server.PORT)
            print("停止服务请运行停止脚本（Windows 为 stop.bat，Linux 为 ./stop.sh）。")
            return 0
        time.sleep(0.3)
    print(f"服务进程已启动（进程号 {child.pid}），但 {START_WAIT} 秒内页面没有应答。请查看日志文件：{LOG_FILE}")
    return 1


def stop() -> int:
    if not PID_FILE.exists():
        print(f"没有找到进程号文件 {PID_FILE} 。")
        print("服务不是用启动脚本启动的，或者已经停止。没有停止任何进程。")
        return 1
    record = read_record()
    if not record:
        print(f"进程号文件 {PID_FILE} 的内容无法识别。没有停止任何进程。")
        return 1
    pid = record["pid"]
    result = end_process(pid, record["mark"])
    if result == "denied":
        print(f"没有权限停止进程 {pid}。请用启动服务时的同一个用户运行停止脚本。没有停止任何进程。")
        return 1
    PID_FILE.unlink(missing_ok=True)
    if result == "gone":
        print(f"进程号文件记录的进程 {pid} 已经不在，或者已经不是本服务。")
        print("没有停止任何进程，已删除进程号文件。")
        return 1
    print(f"服务已停止（进程号 {pid}），已删除进程号文件。")
    return 0


def main() -> int:
    server.setup_output()
    parser = argparse.ArgumentParser(description="在后台启动服务，或停止由启动脚本启动的服务")
    parser.add_argument("action", choices=("start", "stop"))
    args = parser.parse_args()
    return start() if args.action == "start" else stop()


if __name__ == "__main__":
    sys.exit(main())
