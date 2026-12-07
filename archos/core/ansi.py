"""ANSI color codes, terminal geometry, and raw key input utilities."""

from __future__ import annotations

import os
import select
import shutil
import sys
from contextlib import contextmanager
from typing import Iterator

try:
    import termios
    import tty
    HAS_TERMIOS = True
except ImportError:
    HAS_TERMIOS = False


class ANSI:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    ITALIC = "\033[3m"
    UNDERLINE = "\033[4m"
    REVERSE = "\033[7m"

    BLACK = "\033[30m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"
    WHITE = "\033[37m"

    BRIGHT_BLACK = "\033[90m"
    BRIGHT_RED = "\033[91m"
    BRIGHT_GREEN = "\033[92m"
    BRIGHT_YELLOW = "\033[93m"
    BRIGHT_BLUE = "\033[94m"
    BRIGHT_MAGENTA = "\033[95m"
    BRIGHT_CYAN = "\033[96m"
    BRIGHT_WHITE = "\033[97m"

    BG_BLACK = "\033[40m"
    BG_RED = "\033[41m"
    BG_GREEN = "\033[42m"
    BG_YELLOW = "\033[43m"
    BG_BLUE = "\033[44m"
    BG_MAGENTA = "\033[45m"
    BG_CYAN = "\033[46m"
    BG_WHITE = "\033[47m"
    BG_GRAY = "\033[100m"

    CLEAR_SCREEN = "\033[2J\033[H"
    CLEAR_LINE = "\033[2K"
    ALT_SCREEN_ON = "\033[?1049h"
    ALT_SCREEN_OFF = "\033[?1049l"
    HIDE_CURSOR = "\033[?25l"
    SHOW_CURSOR = "\033[?25h"

    @staticmethod
    def move_to(row: int, col: int) -> str:
        return f"\033[{row};{col}H"

    @staticmethod
    def fg_rgb(r: int, g: int, b: int) -> str:
        return f"\033[38;2;{r};{g};{b}m"

    @staticmethod
    def bg_rgb(r: int, g: int, b: int) -> str:
        return f"\033[48;2;{r};{g};{b}m"


def colorize(text: str, *codes: str, enabled: bool = True) -> str:
    if not enabled or not codes:
        return text
    return "".join(codes) + text + ANSI.RESET


def get_terminal_size() -> tuple[int, int]:
    """Return (columns, rows) for the terminal."""
    size = shutil.get_terminal_size(fallback=(100, 30))
    return max(40, size.columns), max(12, size.lines)


def is_interactive_tty() -> bool:
    try:
        if os.environ.get("ARCHOS_FORCE_NON_INTERACTIVE_TTY") == "1":
            return False
        return sys.stdin.isatty() and sys.stdout.isatty() and HAS_TERMIOS
    except Exception:
        return False


@contextmanager
def raw_terminal_mode() -> Iterator[bool]:
    """Put stdin into raw mode if running in a POSIX TTY."""
    if not is_interactive_tty():
        yield False
        return
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        yield True
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)


def read_key(timeout: float | None = None) -> str | None:
    """Read a single keypress or ANSI escape sequence from stdin in raw mode."""
    if not is_interactive_tty():
        ch = sys.stdin.read(1)
        return ch if ch else None

    fd = sys.stdin.fileno()
    if timeout is not None:
        ready, _, _ = select.select([fd], [], [], timeout)
        if not ready:
            return None

    b1 = os.read(fd, 1)
    if not b1:
        return None
    if b1 == b"\x1b":
        # Check if an escape sequence follows
        ready, _, _ = select.select([fd], [], [], 0.03)
        if not ready:
            return "ESC"
        seq = b1
        while True:
            ready, _, _ = select.select([fd], [], [], 0.01)
            if not ready:
                break
            nxt = os.read(fd, 1)
            if not nxt:
                break
            seq += nxt
            if len(seq) >= 6 or (64 <= nxt[0] <= 126 and len(seq) > 2):
                break
        mapping = {
            b"\x1b[A": "UP",
            b"\x1b[B": "DOWN",
            b"\x1b[C": "RIGHT",
            b"\x1b[D": "LEFT",
            b"\x1b[H": "HOME",
            b"\x1b[F": "END",
            b"\x1b[1~": "HOME",
            b"\x1b[4~": "END",
            b"\x1b[3~": "DELETE",
            b"\x1b[5~": "PGUP",
            b"\x1b[6~": "PGDN",
            b"\x1bOP": "F1",
            b"\x1bOQ": "F2",
            b"\x1bOR": "F3",
            b"\x1bOS": "F4",
            b"\x1b[15~": "F5",
            b"\x1b[17~": "F6",
            b"\x1b[18~": "F7",
            b"\x1b[19~": "F8",
            b"\x1b[20~": "F9",
            b"\x1b[21~": "F10",
            b"\x1b[Z": "SHIFT_TAB",
        }
        return mapping.get(seq, seq.decode("utf-8", errors="replace"))

    code = b1[0]
    if code == 13 or code == 10:
        return "ENTER"
    if code == 9:
        return "TAB"
    if code in (127, 8):
        return "BACKSPACE"
    if 1 <= code <= 26:
        return f"CTRL_{chr(code + 64)}"

    # Handle UTF-8 multi-byte characters
    if code >= 0xC0:
        extra = 1 if code < 0xE0 else (2 if code < 0xF0 else 3)
        buf = b1
        for _ in range(extra):
            ready, _, _ = select.select([fd], [], [], 0.02)
            if ready:
                buf += os.read(fd, 1)
        return buf.decode("utf-8", errors="replace")

    return b1.decode("utf-8", errors="replace")
