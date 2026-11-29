"""Start the packaged workbench on a private loopback port."""
import argparse
import asyncio
import errno
import fcntl
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app" / "backend"))
from forgepulse_api import __version__


def show(url, no_browser):
    print(f"ForgePulse {__version__}  ·  {url}", flush=True)
    if not no_browser:
        subprocess.Popen(["/usr/bin/open", url])


def main():
    args = argparse.ArgumentParser(description="ForgePulse 本地工作台")
    args.add_argument("--data-dir", type=Path, default=Path.home() / "Library/Application Support/ForgePulse")
    args.add_argument("--port", type=int, help="指定本机端口，0 表示自动分配")
    args.add_argument("--no-browser", action="store_true", help="仅显示地址")
    options = args.parse_args()
    if options.port is not None and not 0 <= options.port <= 65535:
        args.error("端口须介于 0 和 65535 之间")
    directory = options.data_dir.expanduser().resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # One instance per edition and data directory. The kernel releases the lock on exit.
    lock_path = directory / f".workbench-{__version__}.lock"
    with lock_path.open("a+", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            for _ in range(100):
                lock.seek(0)
                port = lock.read().strip()
                if port.isdecimal():
                    try:
                        with socket.create_connection(("127.0.0.1", int(port)), timeout=0.2):
                            show(f"http://127.0.0.1:{port}/", options.no_browser)
                            return
                    except OSError:
                        pass
                time.sleep(0.1)
            args.exit(1, "已有工作台正在启动，请稍后重试。\n")
        lock.truncate(0)
        os.environ.update(FORGEPULSE_STATIC_DIR=str(ROOT / "app/frontend/dist"),
                          FORGEPULSE_MODEL_PROVIDER="offline", FORGEPULSE_PILOT_LOCAL_WRITE="1",
                          FORGEPULSE_PILOT_DB=str(directory / "pilot.sqlite3"),
                          FORGEPULSE_AUDIT_LOG=str(directory / "audit.jsonl"))
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            # Let a restarted workbench reuse its port while old connections finish closing.
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind(("127.0.0.1", options.port if options.port is not None else 7860))
            except OSError as exc:
                if options.port is not None or exc.errno != errno.EADDRINUSE:
                    raise
                listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
            listener.listen(128)

            async def serve():
                server = uvicorn.Server(uvicorn.Config("forgepulse_api.main:app", host="127.0.0.1",
                                                       port=port, log_level="warning", access_log=False))
                task = asyncio.create_task(server.serve(sockets=[listener]))
                while not server.started and not task.done():
                    await asyncio.sleep(0.05)
                if server.started:
                    lock.seek(0)
                    lock.write(str(port))
                    lock.flush()
                    print(f"本地数据目录：{directory}\n按 Control-C 可停止服务。")
                    show(f"http://127.0.0.1:{port}/", options.no_browser)
                await task
                if not server.started:
                    raise RuntimeError("工作台启动失败")
            try:
                asyncio.run(serve())
            finally:
                lock.truncate(0)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (OSError, RuntimeError, ValueError) as exc:
        sys.exit(f"启动失败：{exc}")
