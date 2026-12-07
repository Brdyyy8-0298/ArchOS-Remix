"""Fun and ASCII terminal commands for ArchOS."""

from __future__ import annotations

import random
import time
from typing import TYPE_CHECKING

from archos.core.ansi import ANSI, colorize, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key

if TYPE_CHECKING:
    from archos.commands.registry import CommandRegistry
    from archos.shell.executor import ExecContext


_FORTUNES = [
    "Keep It Simple, Stupid. — The Arch Way",
    "I use Arch, btw.",
    "With great sudo comes great responsibility.",
    "There is no place like ~.",
    "In memory, no one can persist your mistakes.",
    "Always read the Arch Wiki before panicking.",
]


def cmd_cowsay(args: list[str], ctx: ExecContext, think: bool = False) -> int:
    msg = " ".join(args) if args else ctx.stdin.read().strip() or "Moo! Welcome to ArchOS."
    width = len(msg)
    top = " " + "_" * (width + 2)
    bot = " " + "-" * (width + 2)
    o = "o" if think else "\\"
    cow = (
        f"{top}\n"
        f"< {msg} >\n"
        f"{bot}\n"
        f"        {o}   ^__^\n"
        f"         {o}  (oo)\\_______\n"
        f"            (__)\\       )\\/\\\n"
        f"                ||----w |\n"
        f"                ||     ||\n"
    )
    ctx.stdout.write(cow)
    return 0


def cmd_lolcat(args: list[str], ctx: ExecContext) -> int:
    text = ctx.stdin.read() if not args else " ".join(args) + "\n"
    palette = [ANSI.RED, ANSI.YELLOW, ANSI.GREEN, ANSI.CYAN, ANSI.BLUE, ANSI.MAGENTA]
    if not (ctx.state.use_color and ctx.is_tty):
        ctx.stdout.write(text)
        return 0
    for r_idx, line in enumerate(text.splitlines(keepends=True)):
        out = []
        for c_idx, ch in enumerate(line):
            if ch in ("\n", "\r"):
                out.append(ch)
            else:
                out.append(colorize(ch, palette[(r_idx + c_idx // 2) % len(palette)]))
        ctx.stdout.write("".join(out))
    return 0


_FIGLET_MAP = {
    "A": ["  #  ", " # # ", "#####", "#   #", "#   #"],
    "B": ["#### ", "#   #", "#### ", "#   #", "#### "],
    "C": [" ####", "#    ", "#    ", "#    ", " ####"],
    "D": ["#### ", "#   #", "#   #", "#   #", "#### "],
    "E": ["#####", "#    ", "#### ", "#    ", "#####"],
    "F": ["#####", "#    ", "#### ", "#    ", "#    "],
    "G": [" ####", "#    ", "#  ##", "#   #", " ####"],
    "H": ["#   #", "#   #", "#####", "#   #", "#   #"],
    "I": ["#####", "  #  ", "  #  ", "  #  ", "#####"],
    "L": ["#    ", "#    ", "#    ", "#    ", "#####"],
    "N": ["#   #", "##  #", "# # #", "#  ##", "#   #"],
    "O": [" ### ", "#   #", "#   #", "#   #", " ### "],
    "P": ["#### ", "#   #", "#### ", "#    ", "#    "],
    "R": ["#### ", "#   #", "#### ", "#  # ", "#   #"],
    "S": [" ####", "#    ", " ### ", "    #", "#### "],
    "T": ["#####", "  #  ", "  #  ", "  #  ", "  #  "],
    "U": ["#   #", "#   #", "#   #", "#   #", " ### "],
    "X": ["#   #", " # # ", "  #  ", " # # ", "#   #"],
    " ": ["     ", "     ", "     ", "     ", "     "],
}


def cmd_figlet(args: list[str], ctx: ExecContext) -> int:
    text = (" ".join(args) if args else "ARCHOS").upper()
    rows = [""] * 5
    for ch in text:
        glyph = _FIGLET_MAP.get(ch, [" ??? ", "  ?  ", "  ?  ", "     ", "  ?  "])
        for r in range(5):
            rows[r] += glyph[r] + " "
    ctx.stdout.write("\n".join(rows) + "\n")
    return 0


def cmd_fortune(args: list[str], ctx: ExecContext) -> int:
    ctx.stdout.write(random.choice(_FORTUNES) + "\n")
    return 0


def cmd_cmatrix(args: list[str], ctx: ExecContext) -> int:
    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write("cmatrix: simulated matrix stream (press q in interactive TTY)\n")
        return 0
    cols, rows = get_terminal_size()
    drops = [random.randint(0, rows) for _ in range(cols)]
    chars = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ@#$%&*"
    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR + ANSI.CLEAR_SCREEN)
        try:
            for _ in range(300):
                key = read_key(timeout=0.05)
                if key in ("q", "Q", "ESC", "CTRL_C"):
                    break
                buf = []
                for x in range(1, cols, 2):
                    y = drops[x] % rows + 1
                    ch = random.choice(chars)
                    buf.append(ANSI.move_to(y, x) + ANSI.BRIGHT_WHITE + ch)
                    prev_y = (drops[x] - 1) % rows + 1
                    buf.append(ANSI.move_to(prev_y, x) + ANSI.GREEN + random.choice(chars))
                    clr_y = (drops[x] - 8) % rows + 1
                    buf.append(ANSI.move_to(clr_y, x) + " ")
                    drops[x] += 1
                ctx.stdout.write("".join(buf) + ANSI.RESET)
                ctx.stdout.flush()
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def cmd_sl(args: list[str], ctx: ExecContext) -> int:
    train = [
        "      ====        ________                ___________ ",
        "  _D _|  |_______/        \\__I_I_____===__|_________| ",
        "   |(_)---  |   H\\________/ |   |        =|___ ___|   ",
        "   /     |  |   H  |  |     |   |         ||_| |_||   ",
        "  |      |  |   H  |__--------------------| [___] |   ",
        "  | ________|___H__/__|_____/[][]~\\_______|       |   ",
        "  |/ |   |-----------I_____I [][] []  D   |=======|__ ",
        "__/ =| o |=-~~\\  /~~\\  /~~\\  /~~\\ ____Y___________|__ ",
        " |/-=|___|=    ||    ||    ||    |_____/~\\___/        ",
        "  \\_/      \\O=====O=====O=====O_/      \\_/            ",
    ]
    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write("\n".join(train) + "\n")
        return 0
    cols, rows = get_terminal_size()
    start_row = max(1, rows // 2 - 5)
    ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
    try:
        for offset in range(cols, -56, -3):
            ctx.stdout.write(ANSI.CLEAR_SCREEN)
            for idx, line in enumerate(train):
                if offset >= 0:
                    vis = line[: max(0, cols - offset)]
                    ctx.stdout.write(ANSI.move_to(start_row + idx, offset + 1) + vis)
                else:
                    vis = line[-offset : -offset + cols]
                    ctx.stdout.write(ANSI.move_to(start_row + idx, 1) + vis)
            ctx.stdout.flush()
            time.sleep(0.03)
    finally:
        ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
        ctx.stdout.flush()
    return 0


def cmd_nyancat(args: list[str], ctx: ExecContext) -> int:
    art = (
        "+      o     +              o   \n"
        "    +             o     +       +\n"
        "o          +                    \n"
        "    o  +           +        +   \n"
        "+        o     o       +        \n"
        "  -_-_-_-_-_-_-_,------,        \n"
        "  _-_-_-_-_-_-_-|   /\\_/\\       \n"
        "  -_-_-_-_-_-_-~|__( ^ .^)      \n"
        "  _-_-_-_-_-_-_- \"\"  \"\"         \n"
    )
    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write(art)
        return 0
    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        try:
            for tick in range(40):
                if read_key(timeout=0.08) in ("q", "Q", "ESC", "CTRL_C"):
                    break
                ctx.stdout.write(ANSI.CLEAR_SCREEN)
                shift = "~" if tick % 2 == 0 else "-"
                ctx.stdout.write(colorize(art.replace("-", shift), ANSI.BRIGHT_MAGENTA))
                ctx.stdout.write("\nPress 'q' to exit Nyancat...\n")
                ctx.stdout.flush()
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def cmd_asciiquarium(args: list[str], ctx: ExecContext) -> int:
    fish = ["><(((º>", "<º)))><", "><>", "<><"]
    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write("   ><(((º>       <º)))><    \n~~~~~~~^~~~~~~^~~~~~~~^~~~~~~\n")
        return 0
    cols, rows = get_terminal_size()
    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        try:
            for tick in range(80):
                if read_key(timeout=0.08) in ("q", "Q", "ESC", "CTRL_C"):
                    break
                ctx.stdout.write(ANSI.CLEAR_SCREEN)
                ctx.stdout.write(ANSI.move_to(2, 1) + colorize("~" * cols, ANSI.BRIGHT_CYAN))
                for idx, f in enumerate(fish):
                    x = (tick * (idx + 1) * 2) % max(1, cols - 10) + 1
                    ctx.stdout.write(ANSI.move_to(5 + idx * 3, x) + colorize(f, ANSI.BRIGHT_YELLOW))
                ctx.stdout.write(ANSI.move_to(rows, 1) + colorize("ArchOS Aquarium — press 'q' to quit", ANSI.DIM))
                ctx.stdout.flush()
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def cmd_cava(args: list[str], ctx: ExecContext) -> int:
    if not ctx.is_tty or not is_interactive_tty():
        ctx.stdout.write("▁▃▅▇█▇▅▃▁▂▄▆█▆▄▂\n")
        return 0
    cols, rows = get_terminal_size()
    bars = max(12, min(48, cols // 3))
    blocks = " ▁▂▃▄▅▆▇█"
    with raw_terminal_mode():
        ctx.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        try:
            for _ in range(80):
                if read_key(timeout=0.07) in ("q", "Q", "ESC", "CTRL_C"):
                    break
                ctx.stdout.write(ANSI.CLEAR_SCREEN)
                heights = [random.randint(1, rows - 4) for _ in range(bars)]
                for r in range(rows - 3, 0, -1):
                    line = []
                    for h in heights:
                        ch = "██ " if h >= r else "   "
                        col = ANSI.BRIGHT_RED if r > (rows * 0.7) else (ANSI.BRIGHT_YELLOW if r > (rows * 0.4) else ANSI.BRIGHT_GREEN)
                        line.append(colorize(ch, col))
                    ctx.stdout.write("".join(line) + "\r\n")
                ctx.stdout.write("CAVA Audio Visualizer (simulated) — press 'q' to quit")
                ctx.stdout.flush()
        finally:
            ctx.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            ctx.stdout.flush()
    return 0


def register_fun_commands(registry: CommandRegistry) -> None:
    registry.register("cowsay", lambda a, c: cmd_cowsay(a, c, False), "Configurable speaking cow", "fun")
    registry.register("cowthink", lambda a, c: cmd_cowsay(a, c, True), "Configurable thinking cow", "fun")
    registry.register("lolcat", cmd_lolcat, "Rainbow coloring for text", "fun")
    registry.register("figlet", cmd_figlet, "Display large characters made up of ordinary screen characters", "fun")
    registry.register("toilet", cmd_figlet, "Display large colourful characters", "fun")
    registry.register("fortune", cmd_fortune, "Print a random adage", "fun")
    registry.register("cmatrix", cmd_cmatrix, "Simulates the display from 'The Matrix'", "fun")
    registry.register("sl", cmd_sl, "Cure your bad habit of mistyping", "fun")
    registry.register("nyancat", cmd_nyancat, "Animated Nyancat in terminal", "fun")
    registry.register("asciiquarium", cmd_asciiquarium, "ASCII aquarium animation", "fun")
    registry.register("cava", cmd_cava, "Console-based Audio Visualizer", "fun")
