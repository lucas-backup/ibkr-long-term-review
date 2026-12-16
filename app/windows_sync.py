"""Current-user task. No credentials in arguments, environment or task XML."""
import ctypes as ct
from ctypes import wintypes as wt
import datetime as dt
import getpass
import json
import msvcrt
import os
from pathlib import Path
import subprocess
import sys

import market, service, report, flex

BASE = Path(__file__).resolve().parents[1]
LOCAL = Path(os.environ["LOCALAPPDATA"]) / "IBKR-Daily"
CONFIG = LOCAL / "flex.dpapi"
service.SEED = BASE / "seed"
service.ROOT = LOCAL
OUTPUT = BASE / "runtime" / "site" / "current"


class Blob(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("data", ct.c_void_p)]


def protect(raw, decrypt=False):
    buf = ct.create_string_buffer(raw)
    source = Blob(len(raw), ct.cast(buf, ct.c_void_p))
    dest = Blob()
    api = ct.windll.crypt32
    fn = api.CryptUnprotectData if decrypt else api.CryptProtectData
    if not fn(ct.byref(source), None, None, None, None, 1, ct.byref(dest)):
        raise ct.WinError()
    try:
        return ct.string_at(dest.data, dest.size)
    finally:
        ct.memset(dest.data, 0, dest.size)
        ct.windll.kernel32.LocalFree(ct.c_void_p(dest.data))


def write(path, data):
    tmp = path.with_suffix(path.suffix + ".new")
    tmp.write_bytes(data)
    tmp.replace(path)


def setup():
    print("IBKR 长线复盘 · 只读取报表，凭据由当前 Windows 用户加密保存。")
    query = input("Activity Flex Query ID  ").strip()
    confirm = input("成交预览 Trade Confirmation Query ID（可留空）  ").strip()
    if not query.isdecimal() or (confirm and (not confirm.isdecimal() or confirm == query)):
        raise flex.Check("请检查 Query ID，应为不同的数字编号")
    if not sys.stdin.isatty():
        raise flex.Check("请在本机终端输入")
    token = getpass.getpass("Flex Token（输入隐藏）  ").strip()
    if not token:
        raise flex.Check("缺少 Token")
    quotes = input("向 Yahoo 发送历史快照中的代码及统一周期，更新日线？[y/N]  ").strip().lower() == "y"
    raw = json.dumps(dict(token=token, query=query, confirm=confirm, quotes=quotes)).encode()
    protected = protect(raw)
    if protect(protected, True) != raw:
        raise flex.Check("本地加密自检失败")
    subprocess.run(["powershell.exe", "-NoProfile", "-File", str(BASE/"register.ps1")],
                   check=True, creationflags=subprocess.CREATE_NO_WINDOW)
    write(CONFIG, protected)
    print("配置已加密保存，正在首次同步…")


def publish(state, status):
    OUTPUT.mkdir(exist_ok=True, parents=True)
    pages = report.render(state, status)
    for name in ("charts.html", "index.html"):
        write(OUTPUT/name, pages[name].encode("utf8"))


def check(force=False):
    if not CONFIG.exists():
        print("等待配置 IBKR Flex")
        return 0
    status = LOCAL / "status.json"
    now = service.now()
    if status.exists() and not force:
        previous = json.loads(status.read_text("utf8"))
        if now < dt.datetime.fromisoformat(previous["next"]) and previous["due"] == market.target(now).isoformat():
            return 0
    service.publish = publish
    through = None
    try:
        cfg = json.loads(protect(CONFIG.read_bytes(), True))
        through = service.update(cfg)
        result = "已对账" if through >= market.target(service.now()) else "等待正式账单"
    except Exception as exc:
        result = "同步失败 · " + (str(exc) if isinstance(exc, flex.Check) else type(exc).__name__)
        print(result)
        try:
            state = service.load()
            publish(state, "同步未完成 · 数据截至 " + report.last(state))
        except Exception:
            pass
    now = service.now()
    retry = market.next_check(now, through)
    # The task checks the due time on each quarter hour.
    retry = retry.replace(second=0, microsecond=0)
    info = dict(checked=now.isoformat(), due=market.target(now).isoformat(),
                through=report.last(service.load()), result=result, next=retry.isoformat())
    write(status, json.dumps(info, ensure_ascii=False, indent=2).encode())
    print("下次检查", retry.isoformat(timespec="minutes"))
    return int(through is None)


if __name__ == "__main__":
    LOCAL.mkdir(exist_ok=True, parents=True)
    with (LOCAL/"sync.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit("已有同步任务运行中")
        try:
            if "--setup" in sys.argv:
                setup()
            sys.exit(check("--setup" in sys.argv or "--now" in sys.argv))
        except Exception as exc:
            print(str(exc) if isinstance(exc, flex.Check) else type(exc).__name__)
            sys.exit(1)
