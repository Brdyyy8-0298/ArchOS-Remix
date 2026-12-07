# ArchOS — A Full-Featured Arch Linux Environment Simulator in Python

ArchOS is a **Python 3-powered, Arch Linux-inspired operating system simulator** running completely inside a standard terminal using only the Python standard library.

> **Transparency Note:** ArchOS is a cohesive Python simulation of a Linux userland, filesystem, shell, package manager, and service subsystem. It does **not** run a real Linux kernel, execute native ELF binaries, or achieve binary compatibility with real Arch Linux repositories.

---

## Features

- **In-Memory Virtual Linux Filesystem (`VirtualFileSystem`)**
  - Standard FHS directory layout (`/bin`, `/boot`, `/dev`, `/etc`, `/home/user`, `/lib`, `/lib64`, `/media`, `/mnt`, `/opt`, `/proc`, `/root`, `/run`, `/sbin`, `/srv`, `/sys`, `/tmp`, `/usr/*`, `/var/*`).
  - Real POSIX mode bits (`rwx`, setuid/setgid/sticky), `uid`/`gid` ownership, symbolic links with loop detection, dynamic `/proc/*` and `/sys/*` virtual files, and virtual devices (`/dev/null`, `/dev/zero`, `/dev/random`, `/dev/sda*`).
- **Bash-Inspired Interactive Shell (`archos.shell`)**
  - Proper lexer, recursive-descent AST parser, expander, and stream-based executor (not naive string splitting).
  - Supports single/double quotes, escapes, pipes (`|`), redirections (`>`, `>>`, `<`, `2>`, `2>>`, `2>&1`, `&>`), command chaining (`;`, `&&`, `||`), wildcards (`*`, `?`, `[...]`), tilde expansion (`~`), variables (`$VAR`, `${VAR:-default}`, `$?`, `$$`, `$#`, `$@`), arithmetic (`$((...))`), command substitution (`$(...)`), and scripting (`if/elif/else/fi`, `for`, `while`, `until`, functions).
  - Readline command & VFS path & Pacman package tab completion, command history (`~/.bash_history`), aliases, and `Ctrl+C` handling.
- **Pacman Package Manager & 470+ Package Catalog (`archos.package_manager`)**
  - Operations: `-S`, `-Sy`, `-Su`, `-Syu`, `-Sw`, `-R`, `-Rs`, `-Rns`, `-Rc`, `-Ss`, `-Qs`, `-Si`, `-Qi`, `-Q`, `-Qe`, `-Qd`, `-Qdt`, `-Qu`, `-Ql`, `-Qo`, `-Sc`, `-Scc`, `-U`, `-F`, `-h`.
  - Topological dependency resolution, `provides` matching, conflict detection, version comparison, orphan discovery, `/var/lib/pacman/{local,sync}` and `/var/cache/pacman/pkg` integration, and atomic transactions with full rollback on failure.
  - Installing a package places its commands into `/usr/bin/` and makes them executable; removing it removes its binaries and services.
- **Interactive Terminal Applications & Editors**
  - **Editors:** `nano`, `micro`, `vi`, `vim`, `nvim` (full-screen ANSI raw-mode editors reading/writing the VFS, with non-TTY fallback).
  - **Monitors & Fetchers:** `htop`, `btop`, `top`, `fastfetch`, `neofetch`.
  - **File Managers & Multiplexer:** `mc` (Midnight Commander dual-pane), `ranger`, `lf`, `yazi`, `tmux`.
- **XFCE 4 Desktop Environment (`xfce4`, `xfce4-goodies`, `xorg-server`, `xorg-xinit`)**
  - Install via `sudo pacman -S xfce4 xfce4-goodies xorg-server xorg-xinit`, configure `~/.xinitrc` (e.g. `echo "exec startxfce4" > ~/.xinitrc`), and launch with `startx`, `startx.sh`, or `startxfce4`.
  - Faithful recreation of `xfdesktop` (desktop icons & SVG wallpapers), `xfce4-panel` (Applications menu, tasklist window buttons, workspace pager, systray, clock, launchers; customizable via Settings & `xfconf-query`), `xfwm4` (workspaces, drag/resize/edge-snap, minimize/maximize/shade, `Alt+Tab`), and XFCE apps (`thunar`, `mousepad`, `xfce4-terminal`, `xfce4-settings`, `xfce4-appfinder`, `xfce4-taskmanager`, `xfce4-power-manager`, `ristretto`, `parole`, `orage`, `xfce4-screenshooter`).
  - Configuration stored in `~/.config/xfce4/` XML channels (`xfce4-panel.xml`, `xfwm4.xml`, `xsettings.xml`, `xfce4-desktop.xml`, etc.) and queryable with `xfconf-query`.
- **Shelly — Pacman-Backed GUI App Store (`shelly`)**
  - Install via `sudo pacman -S shelly` and launch via `shelly`, the XFCE Applications menu, or panel launcher.
  - Browse 10 dynamic categories, search repository packages, view dependency/size details, and install/update/uninstall packages directly through ArchOS's `pacman` resolver and atomic transaction engine.
- **Simulated System Administration**
  - Multi-user accounts (`/etc/passwd`, `/etc/group`, `/etc/shadow`, `/etc/sudoers`), `sudo`, `su`, `useradd`, `userdel`, `usermod`, `groupadd`, `passwd`, `chmod`, `chown`, `chgrp`.
  - Process table (`ps`, `kill`, `pkill`, `pgrep`) and `systemd`-like service manager (`systemctl`, `journalctl`).
  - Simulated networking (`ip`, `ifconfig`, `ping`, `curl`, `wget`, `ss`, `netstat`, `nslookup`, `dig`, `traceroute`, `lynx`, `nmap`).

---

## Requirements

- **Python 3.10+** (tested on Python 3.11)
- **Zero external Python dependencies** (uses Python standard library only)
- Runs natively in a standard terminal (with ANSI TUI fallback for XFCE and Shelly) or in Web Preview via `npm run dev`

---

## Running ArchOS

```bash
# Run as a Python module
python3 -m archos

# Or run main.py directly
python3 archos/main.py

# Fast boot or single-command mode
python3 -m archos --fast
python3 -m archos --no-boot -c "fastfetch && pacman -Ss neovim"
```

### Launching XFCE4 & Shelly
```bash
sudo pacman -S xfce4 xfce4-goodies xorg-server xorg-xinit shelly
echo "exec startxfce4" > ~/.xinitrc
startx
```

### Default Accounts
| User | Password | Groups | Sudo |
|---|---|---|---|
| `user` | `user` | `user`, `wheel`, `audio`, `video`, `storage` | Allowed (`NOPASSWD` via `%wheel` in `/etc/sudoers`) |
| `root` | `root` | `root` | Superuser (`uid=0`) |

---

## Non-Persistence Model

**ArchOS is strictly non-persistent by design.** Every launch initializes a clean in-memory virtual filesystem, package database, user table, process table, and shell history. Nothing is ever written to your host filesystem by simulated Linux commands, and all modifications vanish when ArchOS exits.

---

## Supported Commands

- **Filesystem:** `ls`, `eza`, `cd`, `pwd`, `mkdir`, `rmdir`, `touch`, `cp`, `mv`, `rm`, `ln`, `find`, `fd`, `tree`, `stat`, `file`, `du`, `df`, `basename`, `dirname`, `readlink`
- **Text & Viewing:** `cat`, `bat`, `less`, `more`, `head`, `tail`, `grep`, `egrep`, `fgrep`, `rg`, `sort`, `uniq`, `wc`, `cut`, `tr`, `tee`, `diff`, `cmp`, `sed`, `awk`, `gawk`, `jq`, `fzf`
- **System:** `uname`, `hostname`, `hostnamectl`, `uptime`, `whoami`, `id`, `date`, `cal`, `free`, `lscpu`, `lsblk`, `lspci`, `lsusb`, `ps`, `kill`, `pkill`, `pgrep`, `systemctl`, `journalctl`, `dmesg`, `mount`
- **Users & Permissions:** `sudo`, `su`, `passwd`, `useradd`, `userdel`, `usermod`, `groupadd`, `groups`, `chmod`, `chown`, `chgrp`
- **Networking:** `ip`, `ifconfig`, `ping`, `curl`, `wget`, `wget2`, `ss`, `netstat`, `nslookup`, `dig`, `host`, `traceroute`, `lynx`, `nmap`
- **Dev & Utilities:** `pacman`, `which`, `whereis`, `man`, `tldr`, `echo`, `printf`, `clear`, `history`, `alias`, `unalias`, `export`, `env`, `unset`, `sleep`, `time`, `yes`, `xargs`, `bc`, `bash`, `sh`, `python`, `git`, `gcc`, `clang`, `sqlite3`, `reboot`, `shutdown`, `reset`, `help`
- **Desktop & GUI Store:** `startx`, `startx.sh`, `xinit`, `Xorg`, `startxfce4`, `xfce4-session`, `xfwm4`, `xfce4-panel`, `xfdesktop`, `xfce4-settings-manager`, `xfce4-appearance-settings`, `xfwm4-settings`, `xfdesktop-settings`, `xfce4-appfinder`, `xfce4-taskmanager`, `xfce4-power-manager`, `xfce4-terminal`, `thunar`, `mousepad`, `ristretto`, `parole`, `orage`, `xfce4-screenshooter`, `xfconf-query`, `exo-open`, `shelly`
- **Interactive & Fun:** `nano`, `micro`, `vi`, `vim`, `nvim`, `htop`, `btop`, `top`, `fastfetch`, `neofetch`, `mc`, `ranger`, `lf`, `yazi`, `tmux`, `cowsay`, `cowthink`, `lolcat`, `figlet`, `toilet`, `fortune`, `cmatrix`, `sl`, `nyancat`, `asciiquarium`, `cava`

---

## Architecture

```
archos/
├── __main__.py                  # `python3 -m archos` entry point
├── main.py                      # Boot sequence & CLI argument parser
├── core/
│   ├── ansi.py                  # ANSI codes, terminal size, raw keypress reader
│   ├── exceptions.py            # VFS, package, and shell exception hierarchy
│   └── kernel.py                # Central kernel coordinating all subsystems
├── filesystem/
│   ├── nodes.py                 # Inode/VNode models (file, dir, symlink, devices)
│   ├── paths.py                 # POSIX path normalization & tilde expansion
│   ├── permissions.py           # Mode formatting, chmod parsing, DAC checks
│   └── virtual_fs.py            # In-memory FHS virtual filesystem & globbing
├── system/
│   ├── configuration.py         # Kernel info, /etc files, /proc generators, network
│   ├── processes.py             # Simulated process table
│   ├── services.py              # Systemd-like unit manager & journal
│   └── users.py                 # User/group DB synced with /etc/{passwd,group,shadow,sudoers}
├── packages/
│   ├── catalog.py               # Simulated Arch Linux package catalog
│   ├── desktop_catalog.py       # Xorg, XFCE4, xfce4-goodies, themes & Shelly specs
│   └── metadata.py              # PackageSpec & InstalledPackage schemas
├── package_manager/
│   ├── database.py              # /var/lib/pacman/{local,sync} & cache management
│   ├── pacman.py                # Pacman CLI interface
│   ├── repositories.py          # Repository catalog & provider lookup
│   ├── resolver.py              # Dependency, conflict, upgrade & orphan resolution
│   └── transactions.py          # Atomic install/remove with snapshot rollback
├── desktop/
│   ├── xfconf.py                # ~/.config/xfce4 XML channel store
│   ├── wm.py                    # XFWM4 window & workspace manager
│   ├── apps.py                  # Thunar, Mousepad, Terminal, Settings, Ristretto, Orage, etc.
│   ├── session.py               # DesktopSession, .desktop scanner & .xinitrc parser
│   ├── tui_renderer.py          # Native Python ANSI TUI fallback for XFCE & Shelly
│   └── gui_bridge.py            # Dual-mode OSC/pipe bridge & desktop commands
├── shell/
│   ├── builtins.py              # Shell builtins (cd, export, test, source, etc.)
│   ├── completion.py            # Readline tab completion
│   ├── executor.py              # AST interpreter, pipelines, redirections, scripts
│   ├── expander.py              # Variables, arithmetic, command subst, globbing
│   ├── history.py               # In-memory & ~/.bash_history manager
│   ├── lexer.py                 # Quote-aware Bash tokenizer
│   ├── parser.py                # Recursive-descent AST parser
│   └── shell.py                 # Interactive REPL loop
├── commands/                    # Modular command implementations + registry
├── applications/                # Interactive editors, monitors, file managers, tmux, shelly
└── tests/
    └── test_archos.py           # Automated unit and integration test suite
```

---

## Running Tests

```bash
python3 -m unittest discover -s archos/tests -v
```

---

## Limitations

- Implements a practical subset of Bash syntax (no background job control `&` / `fg` / `bg`, process substitution `<(...)`, or associative arrays).
- Complex GNU utilities (`sed`, `awk`, `gcc`, `git`) implement focused simulated subsets rather than full compilers or POSIX engines.
- Graphical third-party applications installed via `pacman` (e.g., `firefox`, `gimp`, `blender`) run as simulated graphical sessions inside XFCE4 (`startx`), and report cleanly if invoked without Xorg/XFCE installed.

---

## Contributing

1. Add new package definitions to `archos/packages/catalog.py` or `archos/packages/desktop_catalog.py`.
2. Add command handlers under `archos/commands/` and register them in `CommandRegistry`.
3. Add integration tests in `archos/tests/test_archos.py` and run `python3 -m unittest discover -s archos/tests -v`.
