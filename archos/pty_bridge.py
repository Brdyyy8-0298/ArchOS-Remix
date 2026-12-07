"""JSON-over-stdio PTY bridge for spawning ArchOS with terminal and GUI event channels."""

from __future__ import annotations

import base64
import fcntl
import json
import os
import pty
import select
import signal
import struct
import subprocess
import sys
import termios

GUI_PREFIX = b"\x1b]777;archos-gui;"
GUI_SUFFIX = b"\x07"


def set_winsize(fd: int, rows: int, cols: int) -> None:
    try:
        winsize = struct.pack("HHHH", rows, cols, 0, 0)
        fcntl.ioctl(fd, termios.TIOCSWINSZ, winsize)
    except Exception:
        pass


def _trailing_prefix_len(buf: bytes, needle: bytes) -> int:
    max_len = min(len(buf), len(needle) - 1)
    for k in range(max_len, 0, -1):
        if buf.endswith(needle[:k]):
            return k
    return 0


def main() -> int:
    cols = int(sys.argv[1]) if len(sys.argv) > 1 else 100
    rows = int(sys.argv[2]) if len(sys.argv) > 2 else 30

    master, slave = pty.openpty()
    set_winsize(master, rows, cols)

    gui_r, gui_w = os.pipe()
    os.set_inheritable(gui_r, True)

    env = dict(os.environ)
    env["TERM"] = "xterm-256color"
    env["COLUMNS"] = str(cols)
    env["LINES"] = str(rows)
    env["ARCHOS_GUI_BRIDGE"] = "1"
    env["ARCHOS_GUI_EVENT_FD"] = str(gui_r)

    proc = subprocess.Popen(
        [sys.executable, "-m", "archos", "--fast"],
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=env,
        preexec_fn=os.setsid,
        pass_fds=(gui_r,),
        close_fds=True,
    )
    os.close(slave)
    os.close(gui_r)

    stdin_fd = sys.stdin.fileno()
    in_buf = b""
    out_buf = b""

    def emit(obj: dict) -> None:
        sys.stdout.write(json.dumps(obj) + "\n")
        sys.stdout.flush()

    def process_pty_bytes(chunk: bytes) -> None:
        nonlocal out_buf
        out_buf += chunk
        while out_buf:
            idx = out_buf.find(GUI_PREFIX)
            if idx == -1:
                hold = _trailing_prefix_len(out_buf, GUI_PREFIX)
                send_len = len(out_buf) - hold
                if send_len > 0:
                    emit({"type": "data", "data": base64.b64encode(out_buf[:send_len]).decode("ascii")})
                out_buf = out_buf[send_len:]
                break

            if idx > 0:
                emit({"type": "data", "data": base64.b64encode(out_buf[:idx]).decode("ascii")})
                out_buf = out_buf[idx:]

            end = out_buf.find(GUI_SUFFIX, len(GUI_PREFIX))
            if end == -1:
                break

            json_bytes = out_buf[len(GUI_PREFIX):end]
            out_buf = out_buf[end + 1 :]
            try:
                state = json.loads(json_bytes.decode("utf-8"))
                req_id = state.pop("_reqId", None) if isinstance(state, dict) else None
                emit({"type": "gui_state", "state": state, "reqId": req_id})
            except Exception:
                pass

    try:
        while True:
            watch = [master]
            if stdin_fd >= 0:
                watch.append(stdin_fd)
            rlist, _, _ = select.select(watch, [], [], 0.1)

            if master in rlist:
                try:
                    chunk = os.read(master, 65536)
                    if not chunk:
                        break
                    process_pty_bytes(chunk)
                except OSError:
                    break

            if stdin_fd in rlist:
                raw = os.read(stdin_fd, 65536)
                if not raw:
                    break
                in_buf += raw
                while b"\n" in in_buf:
                    line, in_buf = in_buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except Exception:
                        continue
                    mtype = msg.get("type")
                    if mtype == "input":
                        payload = base64.b64decode(msg.get("data", ""))
                        os.write(master, payload)
                    elif mtype == "gui_event":
                        ev = dict(msg.get("event") or {})
                        if msg.get("reqId") is not None:
                            ev["_reqId"] = msg.get("reqId")
                        try:
                            os.write(gui_w, (json.dumps(ev) + "\n").encode("utf-8"))
                        except OSError:
                            pass
                    elif mtype == "resize":
                        c = max(40, int(msg.get("cols", 100)))
                        r = max(12, int(msg.get("rows", 30)))
                        set_winsize(master, r, c)
                        try:
                            os.killpg(os.getpgid(proc.pid), signal.SIGWINCH)
                        except Exception:
                            pass

            if proc.poll() is not None:
                while True:
                    r2, _, _ = select.select([master], [], [], 0.05)
                    if not r2:
                        break
                    try:
                        chunk = os.read(master, 65536)
                        if not chunk:
                            break
                        process_pty_bytes(chunk)
                    except OSError:
                        break
                if out_buf:
                    emit({"type": "data", "data": base64.b64encode(out_buf).decode("ascii")})
                    out_buf = b""
                break
    finally:
        for fd in (master, gui_w):
            try:
                os.close(fd)
            except Exception:
                pass
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1)
            except Exception:
                proc.kill()
        emit({"type": "exit", "code": proc.returncode or 0})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
