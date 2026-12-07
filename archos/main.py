"""CLI entry point for ArchOS Linux Simulator."""

from __future__ import annotations

import argparse
import os
import sys
import time

# Allow running directly as `python3 archos/main.py`
if __package__ is None or __package__ == "":
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from archos import __distro__, __kernel_release__
from archos.core.ansi import ANSI, colorize
from archos.core.kernel import ArchOSKernel


def print_boot_sequence(fast: bool = False) -> None:
    delay = 0.0 if fast else 0.03
    sys.stdout.write(ANSI.CLEAR_SCREEN)
    kernel_msgs = [
        f"[    0.000000] Linux version {__kernel_release__} (builduser@archos) (gcc 14.2.1)",
        "[    0.214010] x86/fpu: Supporting XSAVE feature 0x001: 'x87 floating point registers'",
        "[    0.641200] EXT4-fs (sda2): mounted filesystem with ordered data mode",
        "[    0.982100] systemd[1]: ArchOS rolling initramfs handoff complete.",
    ]
    for msg in kernel_msgs:
        sys.stdout.write(colorize(msg, ANSI.DIM) + "\n")
        if delay:
            time.sleep(delay)

    services = [
        "Started Journal Service.",
        "Started Rule-based Manager for Device Events and Files.",
        "Started D-Bus System Message Bus.",
        "Started Network Manager.",
        "Reached target Multi-User System.",
    ]
    for s in services:
        ok = colorize("  OK  ", ANSI.BRIGHT_GREEN, ANSI.BOLD)
        sys.stdout.write(f"[{ok}] {s}\n")
        if delay:
            time.sleep(delay)

    sys.stdout.write("\n")
    sys.stdout.write(colorize(f"{__distro__} {__kernel_release__} (tty1)", ANSI.BRIGHT_CYAN, ANSI.BOLD) + "\n\n")
    sys.stdout.write("archos login: " + colorize("user", ANSI.BRIGHT_GREEN) + " (automatic login)\n")
    sys.stdout.write(colorize("Type 'help' or 'cat ~/README.txt' to get started. Memory is non-persistent.\n\n", ANSI.YELLOW))
    sys.stdout.flush()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="archos", description="ArchOS — Arch Linux Environment Simulator")
    parser.add_argument("-c", "--command", help="Execute a shell command and exit")
    parser.add_argument("--no-boot", action="store_true", help="Skip boot sequence animation")
    parser.add_argument("--fast", action="store_true", help="Minimal delay during boot sequence")
    args = parser.parse_args(argv)

    kernel = ArchOSKernel()

    if args.command is not None:
        return kernel.shell.run_command(args.command, interactive=False)

    while True:
        if not args.no_boot:
            print_boot_sequence(fast=args.fast)
        outcome = kernel.shell.run_repl()
        if outcome == "reboot":
            sys.stdout.write(colorize("\n:: Rebooting ArchOS (guest simulation)...\n", ANSI.YELLOW))
            kernel.reset_system()
            time.sleep(0.2)
            continue
        if outcome == "shutdown":
            sys.stdout.write(colorize("\n:: Powering off ArchOS. All in-memory state discarded.\n", ANSI.CYAN))
        break
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
