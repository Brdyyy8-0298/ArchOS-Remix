"""Interactive Arch Linux-inspired CLI/TUI system installer engine for ArchOS.

Integrates directly with the centralized ephemeral VirtualFileSystem, shared
PackageDatabase/RepositoryManager, UserManager, and SystemConfig. Never writes
to the host OS, never creates a separate filesystem, and never persists across
runtime resets.
"""

from __future__ import annotations

import hashlib
import json
import math
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from archos.packages.metadata import InstalledPackage, PackageSpec

if TYPE_CHECKING:
    from archos.core.kernel import ArchOSKernel


# ---------------------------------------------------------------------------
# Installer Option Tables
# ---------------------------------------------------------------------------

TIMEZONES: tuple[str, ...] = (
    "UTC",
    "America/New_York",
    "America/Chicago",
    "America/Denver",
    "America/Los_Angeles",
    "America/Toronto",
    "America/Sao_Paulo",
    "Europe/London",
    "Europe/Berlin",
    "Europe/Paris",
    "Europe/Stockholm",
    "Europe/Warsaw",
    "Asia/Tokyo",
    "Asia/Seoul",
    "Asia/Singapore",
    "Asia/Kolkata",
    "Australia/Sydney",
)

LOCALES: tuple[str, ...] = (
    "en_US.UTF-8",
    "en_GB.UTF-8",
    "de_DE.UTF-8",
    "fr_FR.UTF-8",
    "es_ES.UTF-8",
    "pt_BR.UTF-8",
    "ja_JP.UTF-8",
    "ko_KR.UTF-8",
    "pl_PL.UTF-8",
    "sv_SE.UTF-8",
)

KEYMAPS: tuple[str, ...] = (
    "us",
    "uk",
    "de",
    "fr",
    "es",
    "br-abnt2",
    "jp106",
    "dvorak",
    "colemak",
)

ARCHITECTURES: tuple[str, ...] = ("x86_64", "x86_64_v3", "aarch64")

BOOTLOADERS: tuple[dict[str, Any], ...] = (
    {"id": "grub", "name": "GRUB 2", "modes": ("uefi", "bios"), "desc": "GNU GRUB — universal UEFI & BIOS bootloader", "packages": ("grub", "efibootmgr")},
    {"id": "systemd-boot", "name": "systemd-boot", "modes": ("uefi",), "desc": "Lightweight UEFI boot manager built into systemd", "packages": ("efibootmgr",)},
    {"id": "refind", "name": "rEFInd", "modes": ("uefi",), "desc": "Graphical UEFI boot manager with auto-detection", "packages": ("refind", "efibootmgr")},
)

KERNELS: tuple[dict[str, str], ...] = (
    {"id": "linux", "name": "linux (Stable)", "desc": "Latest stable Arch Linux kernel and modules"},
    {"id": "linux-lts", "name": "linux-lts (Long-Term)", "desc": "Long-term support kernel for stability"},
    {"id": "linux-zen", "name": "linux-zen (Desktop/Gaming)", "desc": "Tuned kernel for desktop responsiveness"},
)

FILESYSTEMS: tuple[dict[str, str], ...] = (
    {"id": "btrfs", "name": "Btrfs", "desc": "Copy-on-write filesystem with subvolumes & snapshots", "tool": "btrfs-progs"},
    {"id": "ext4", "name": "Ext4", "desc": "Mature, battle-tested Linux journaling filesystem", "tool": "e2fsprogs"},
    {"id": "xfs", "name": "XFS", "desc": "High-performance 64-bit journaling filesystem", "tool": "xfsprogs"},
)

SWAP_MODES: tuple[dict[str, str], ...] = (
    {"id": "zram", "name": "zram (Compressed RAM)", "desc": "Fast in-memory compressed swap via zram-generator"},
    {"id": "swapfile", "name": "Swapfile (/swapfile)", "desc": "Flexible file-backed swap on root partition"},
    {"id": "partition", "name": "Dedicated Swap Partition", "desc": "Traditional Linux swap partition"},
    {"id": "none", "name": "No Swap", "desc": "Disable swap completely"},
)

DESKTOP_ENVIRONMENTS: tuple[dict[str, Any], ...] = (
    {
        "id": "xfce",
        "name": "XFCE 4.20",
        "desc": "Fast, lightweight, traditional desktop environment",
        "dm": "lightdm",
        "session_cmd": "startxfce4",
        "packages": ("xorg-server", "xorg-xinit", "xfce4", "xfce4-goodies", "lightdm", "lightdm-gtk-greeter", "pipewire", "networkmanager"),
    },
    {
        "id": "kde",
        "name": "KDE Plasma 6",
        "desc": "Feature-rich, modern Qt6 desktop with KWin & Dolphin",
        "dm": "sddm",
        "session_cmd": "startplasma-wayland",
        "packages": ("plasma-desktop", "kwin", "konsole", "dolphin", "sddm", "qt6-base", "wayland", "pipewire", "networkmanager"),
    },
    {
        "id": "gnome",
        "name": "GNOME 47",
        "desc": "Clean, distraction-free GTK4 Wayland desktop",
        "dm": "gdm",
        "session_cmd": "gnome-session",
        "packages": ("gnome-shell", "mutter", "gnome-terminal", "nautilus", "gdm", "gtk4", "wayland", "pipewire", "networkmanager"),
    },
    {
        "id": "lxde",
        "name": "LXDE",
        "desc": "Ultra-lightweight X11 desktop for low-resource systems",
        "dm": "lxdm",
        "session_cmd": "startlxde",
        "packages": ("xorg-server", "xorg-xinit", "lxde-common", "openbox", "pcmanfm", "lxterminal", "lxdm", "networkmanager"),
    },
    {
        "id": "lxqt",
        "name": "LXQt",
        "desc": "Lightweight, modular Qt6 desktop environment",
        "dm": "sddm",
        "session_cmd": "startlxqt",
        "packages": ("xorg-server", "xorg-xinit", "lxqt-session", "qt6-base", "pcmanfm-qt", "qterminal", "sddm", "networkmanager"),
    },
    {
        "id": "i3",
        "name": "i3",
        "desc": "Dynamic keyboard-driven tiling window manager",
        "dm": "lightdm",
        "session_cmd": "i3",
        "packages": ("xorg-server", "xorg-xinit", "i3-wm", "i3status", "dmenu", "alacritty", "lightdm", "lightdm-gtk-greeter", "networkmanager"),
    },
    {
        "id": "openbox",
        "name": "Openbox",
        "desc": "Minimal, highly configurable stacking window manager",
        "dm": "lightdm",
        "session_cmd": "openbox-session",
        "packages": ("xorg-server", "xorg-xinit", "openbox", "obconf", "tint2", "rofi", "xfce4-terminal", "lightdm", "lightdm-gtk-greeter", "networkmanager"),
    },
    {
        "id": "minimal",
        "name": "Minimal CLI",
        "desc": "Pure Arch Linux command-line base with no GUI server",
        "dm": "",
        "session_cmd": "",
        "packages": ("networkmanager", "openssh"),
    },
)

DOWNLOAD_SPEED_PRESETS: dict[str, dict[str, Any]] = {
    "slow": {"id": "slow", "label": "Slow (1.0 MiB/s)", "kib_s": 1024.0},
    "average": {"id": "average", "label": "Average (8.5 MiB/s)", "kib_s": 8704.0},
    "fast": {"id": "fast", "label": "Fast (35.0 MiB/s)", "kib_s": 35840.0},
    "custom": {"id": "custom", "label": "Custom Speed", "kib_s": 5120.0},
}

CUSTOM_SPEED_SAMPLES_KIB: tuple[tuple[str, float], ...] = (
    ("512 KiB/s", 512.0),
    ("1 MiB/s", 1024.0),
    ("5 MiB/s", 5120.0),
    ("10 MiB/s", 10240.0),
    ("50 MiB/s", 51200.0),
)

INSTALL_SPEED_PRESETS: dict[str, dict[str, Any]] = {
    "slow": {"id": "slow", "label": "Slow HDD (14 MiB/s)", "kib_s": 14336.0},
    "average": {"id": "average", "label": "Average SSD (48 MiB/s)", "kib_s": 49152.0},
    "fast": {"id": "fast", "label": "Fast NVMe (140 MiB/s)", "kib_s": 143360.0},
    "custom": {"id": "custom", "label": "Custom Speed", "kib_s": 49152.0},
}

PACKAGE_CATEGORIES: tuple[dict[str, Any], ...] = (
    {
        "id": "development",
        "name": "Development tools",
        "packages": ("git", "base-devel", "gcc", "python", "nodejs", "rust", "go", "docker", "neovim", "vim", "code"),
    },
    {
        "id": "browsers",
        "name": "Browsers",
        "packages": ("firefox", "chromium", "qutebrowser", "lynx"),
    },
    {
        "id": "graphics",
        "name": "Graphics applications",
        "packages": ("gimp", "inkscape", "blender", "krita", "imagemagick"),
    },
    {
        "id": "multimedia",
        "name": "Multimedia",
        "packages": ("vlc", "mpv", "ffmpeg", "obs-studio", "audacity", "pipewire-pulse"),
    },
    {
        "id": "networking",
        "name": "Networking",
        "packages": ("networkmanager", "openssh", "curl", "wget", "nmap", "wireguard-tools", "ufw", "iptables-nft"),
    },
    {
        "id": "system",
        "name": "System utilities",
        "packages": ("htop", "btop", "fastfetch", "tmux", "zsh", "rsync", "timeshift", "shelly", "arch-install-scripts"),
    },
    {
        "id": "gaming",
        "name": "Gaming tools",
        "packages": ("steam", "lutris", "wine", "gamemode", "mangohud", "vulkan-radeon"),
    },
)


def _spec(
    name: str,
    version: str,
    desc: str,
    dl_kib: int,
    inst_kib: int,
    *,
    repo: str = "extra",
    depends: tuple[str, ...] = (),
    conflicts: tuple[str, ...] = (),
    category: str = "system",
    commands: tuple[str, ...] = (),
) -> PackageSpec:
    return PackageSpec(
        name=name,
        version=version,
        description=desc,
        repo=repo,
        depends=depends,
        conflicts=conflicts,
        download_size=dl_kib,
        installed_size=inst_kib,
        category=category,
        commands=commands,
    )


# Realistic Arch package metadata for installer-specific packages & realistic sizes (in KiB)
INSTALLER_EXTRA_SPECS: dict[str, PackageSpec] = {
    s.name: s
    for s in (
        # Core base & kernels
        _spec("base", "3-2", "Minimal package set to define a basic Arch Linux installation", 14200, 48600, repo="core", depends=("glibc", "bash", "systemd", "pacman")),
        _spec("glibc", "2.41-1", "GNU C Library", 10400, 47200, repo="core"),
        _spec("bash", "5.2.037-1", "The GNU Bourne Again shell", 1920, 8400, repo="core", depends=("glibc",), commands=("bash",)),
        _spec("systemd", "257.2-1", "System and service manager", 9600, 34800, repo="core", depends=("glibc",)),
        _spec("pacman", "7.0.0-3", "A library-based package manager with dependency support", 980, 4900, repo="core", depends=("glibc", "bash"), commands=("pacman",)),
        _spec("sudo", "1.9.16-1", "Give certain users the ability to run commands as root", 1840, 7200, repo="core", depends=("glibc",), commands=("sudo",)),
        _spec("nano", "8.3-1", "Pico editor clone with enhancements", 640, 2600, repo="core", depends=("glibc",), commands=("nano",)),
        _spec("linux", "6.13.4.arch1-1", "The Linux kernel and modules", 134144, 198656, repo="core", depends=("base", "mkinitcpio")),
        _spec("linux-lts", "6.12.16-1", "The LTS Linux kernel and modules", 126976, 186368, repo="core", depends=("base", "mkinitcpio")),
        _spec("linux-zen", "6.13.4.zen1-1", "The Linux ZEN kernel and modules", 139264, 206848, repo="core", depends=("base", "mkinitcpio")),
        _spec("linux-firmware", "20250211-1", "Firmware files for Linux", 118784, 294912, repo="core"),
        _spec("mkinitcpio", "39.2-2", "Modular initramfs image creation utility", 420, 1480, repo="core", depends=("bash", "systemd"), commands=("mkinitcpio",)),
        _spec("iptables", "1:1.8.11-1", "Linux kernel packet control tool (legacy)", 520, 2100, repo="core", conflicts=("iptables-nft",)),
        # Bootloaders & filesystem tools
        _spec("grub", "2:2.12-3", "GNU GRand Unified Bootloader (2)", 16400, 52400, repo="core", commands=("grub-install", "grub-mkconfig")),
        _spec("efibootmgr", "18-3", "Linux user-space application to modify the EFI Boot Manager", 380, 960, repo="core", commands=("efibootmgr",)),
        _spec("refind", "0.14.2-1", "An EFI boot manager utility", 6900, 14200, repo="extra", commands=("refind-install",)),
        _spec("os-prober", "1.83-1", "Utility to detect other OSes on a set of drives", 240, 680, repo="extra", commands=("os-prober",)),
        _spec("btrfs-progs", "6.12-1", "Btrfs filesystem utilities", 1420, 6200, repo="core", commands=("btrfs", "mkfs.btrfs")),
        _spec("e2fsprogs", "1.47.2-1", "Ext2/3/4 filesystem utilities", 1580, 6800, repo="core", commands=("mkfs.ext4", "fsck.ext4")),
        _spec("xfsprogs", "6.12.0-1", "XFS filesystem utilities", 1490, 5900, repo="core", commands=("mkfs.xfs",)),
        _spec("dosfstools", "4.2-5", "DOS filesystem utilities", 220, 640, repo="core", commands=("mkfs.fat",)),
        _spec("zram-generator", "1.2.1-1", "Systemd unit generator for zram swap devices", 540, 1320, repo="extra"),
        _spec("arch-install-scripts", "29-1", "Scripts to aid in installing Arch Linux", 180, 420, repo="extra", commands=("genfstab", "arch-chroot", "pacstrap")),
        # Audio / Display / Wayland / Qt / GTK stacks
        _spec("wayland", "1.23.1-1", "A computer display server protocol", 160, 740, repo="extra"),
        _spec("pipewire", "1:1.2.7-1", "Low-latency audio/video router and processor", 3420, 14800, repo="extra", depends=("systemd",)),
        _spec("pipewire-pulse", "1:1.2.7-1", "Low-latency audio/video router (PulseAudio replacement)", 480, 1520, repo="extra", depends=("pipewire",), conflicts=("pulseaudio",)),
        _spec("pulseaudio", "17.0-3", "A featureful, general-purpose sound server", 1820, 7900, repo="extra", conflicts=("pipewire-pulse",)),
        _spec("qt6-base", "6.8.2-1", "A cross-platform application and UI framework (Qt6)", 18600, 74200, repo="extra", depends=("glibc", "wayland")),
        _spec("gtk4", "1:4.16.12-1", "GObject-based multi-platform GUI toolkit", 11400, 54800, repo="extra", depends=("glibc", "wayland")),
        _spec("lightdm", "1:1.32.0-6", "A lightweight display manager", 1120, 4800, repo="extra", depends=("systemd",)),
        _spec("lightdm-gtk-greeter", "1:2.0.9-1", "GTK+ greeter for LightDM", 320, 1100, repo="extra", depends=("lightdm",)),
        _spec("sddm", "0.21.0-6", "QML based X11 and Wayland display manager", 4900, 11800, repo="extra", depends=("qt6-base", "systemd")),
        _spec("gdm", "47.0-1", "Display manager and login screen for GNOME", 1850, 7600, repo="extra", depends=("gtk4", "systemd")),
        _spec("lxdm", "0.5.3-11", "Lightweight X11 Display Manager", 380, 1420, repo="extra"),
        # KDE Plasma
        _spec("kwin", "6.3.1-1", "An easy to use, but flexible, composited Window Manager", 14200, 49600, repo="extra", depends=("qt6-base", "wayland")),
        _spec("plasma-desktop", "6.3.1-1", "KDE Plasma Desktop environment", 68400, 245760, repo="extra", depends=("kwin", "qt6-base", "pipewire")),
        _spec("konsole", "24.12.2-1", "KDE terminal emulator", 2680, 9400, repo="extra", depends=("qt6-base",), commands=("konsole",)),
        _spec("dolphin", "24.12.2-1", "KDE File Manager", 4920, 18200, repo="extra", depends=("qt6-base",), commands=("dolphin",)),
        # GNOME
        _spec("mutter", "47.4-1", "Window manager and compositor for GNOME", 4600, 19800, repo="extra", depends=("gtk4", "wayland")),
        _spec("gnome-shell", "1:47.4-1", "Next generation desktop shell", 54200, 196608, repo="extra", depends=("mutter", "gtk4", "pipewire")),
        _spec("gnome-terminal", "3.54.2-1", "The GNOME Terminal Emulator", 1980, 7800, repo="extra", depends=("gtk4",), commands=("gnome-terminal",)),
        _spec("nautilus", "47.2-1", "Default file manager for GNOME", 3420, 14600, repo="extra", depends=("gtk4",), commands=("nautilus",)),
        # LXDE / LXQt / i3 / Openbox
        _spec("openbox", "3.6.1-12", "Highly configurable and lightweight X11 window manager", 1120, 4200, repo="extra", commands=("openbox",)),
        _spec("obconf", "2.0.4-9", "GTK+ utility for configuring Openbox", 280, 940, repo="extra", depends=("openbox",), commands=("obconf",)),
        _spec("tint2", "17.0.2-3", "Basic, good-looking task manager for WMs", 640, 2200, repo="extra", commands=("tint2",)),
        _spec("rofi", "1.7.7-1", "A window switcher, application launcher and dmenu replacement", 920, 3100, repo="extra", commands=("rofi",)),
        _spec("lxde-common", "0.99.2-4", "Common files of the LXDE Desktop", 2400, 8200, repo="extra", depends=("openbox",)),
        _spec("pcmanfm", "1.3.2-2", "Extremely fast and lightweight file manager", 840, 3200, repo="extra", commands=("pcmanfm",)),
        _spec("lxterminal", "0.4.0-3", "VTE-based terminal emulator for LXDE", 420, 1480, repo="extra", commands=("lxterminal",)),
        _spec("lxqt-session", "2.1.0-1", "The LXQt session manager", 18400, 64200, repo="extra", depends=("qt6-base",)),
        _spec("pcmanfm-qt", "2.1.0-1", "The LXQt file manager, Qt port of PCManFM", 1420, 5600, repo="extra", depends=("qt6-base",), commands=("pcmanfm-qt",)),
        _spec("qterminal", "2.1.0-1", "A lightweight Qt-based terminal emulator", 860, 2900, repo="extra", depends=("qt6-base",), commands=("qterminal",)),
        _spec("i3-wm", "4.24-1", "Improved dynamic tiling window manager", 1480, 4600, repo="extra", commands=("i3",)),
        _spec("i3status", "2.15-1", "Generates status bar to use with i3bar", 180, 520, repo="extra", commands=("i3status",)),
        _spec("dmenu", "5.3-1", "Generic menu for X", 95, 240, repo="extra", commands=("dmenu",)),
        _spec("alacritty", "0.15.0-1", "A cross-platform, GPU-accelerated terminal emulator", 3840, 12400, repo="extra", commands=("alacritty",)),
        # Extra category apps
        _spec("code", "1.97.2-1", "The Open Source build of Visual Studio Code", 74200, 298000, repo="extra", category="development", commands=("code",)),
        _spec("qutebrowser", "3.4.0-1", "A keyboard-driven, vim-like browser based on Qt6", 4820, 19600, repo="extra", depends=("qt6-base", "python"), category="browsers", commands=("qutebrowser",)),
        _spec("lynx", "2.9.2-1", "A text browser for the World Wide Web", 1640, 5400, repo="extra", category="browsers", commands=("lynx",)),
        _spec("krita", "5.2.9-1", "Edit and paint images", 82400, 248000, repo="extra", depends=("qt6-base",), category="graphics", commands=("krita",)),
        _spec("obs-studio", "31.0.1-1", "Free, open source software for live streaming and recording", 36800, 128000, repo="extra", depends=("ffmpeg", "qt6-base"), category="multimedia", commands=("obs",)),
        _spec("audacity", "1:3.7.1-1", "A program that lets you manipulate digital audio waveforms", 21400, 78200, repo="extra", category="multimedia", commands=("audacity",)),
        _spec("wireguard-tools", "1.0.20210914-4", "Next generation secure network tunnel tools", 260, 740, repo="extra", category="networking", commands=("wg", "wg-quick")),
        _spec("ufw", "0.36.2-4", "Uncomplicated and easy to use CLI tool for managing a netfilter firewall", 420, 1840, repo="extra", depends=("python",), category="networking", commands=("ufw",)),
        _spec("timeshift", "24.06.5-1", "A system restore utility for Linux", 1840, 6200, repo="extra", depends=("rsync",), category="system", commands=("timeshift",)),
        _spec("steam", "1.0.0.81-2", "Valve's digital software delivery system", 42600, 148000, repo="multilib", category="gaming", commands=("steam",)),
        _spec("lutris", "0.5.18-1", "Open Gaming Platform", 6400, 24800, repo="extra", depends=("python", "wine"), category="gaming", commands=("lutris",)),
        _spec("wine", "10.1-1", "A compatibility layer for running Windows programs", 88400, 512000, repo="multilib", category="gaming", commands=("wine",)),
        _spec("gamemode", "1.8.2-1", "A daemon/lib combo that optimises Linux gaming performance", 320, 1080, repo="extra", category="gaming", commands=("gamemoderun",)),
        _spec("mangohud", "0.7.2-2", "A Vulkan and OpenGL overlay for monitoring FPS, temperatures, CPU/GPU load", 3240, 11400, repo="extra", category="gaming", commands=("mangohud",)),
        _spec("vulkan-radeon", "1:24.3.4-1", "Open-source Vulkan driver for AMD GPUs", 8920, 32400, repo="extra", category="gaming"),
    )
}

# Realistic download/install size overrides (KiB) when a repo_mgr package has very tiny placeholder sizes
REALISTIC_SIZE_FLOOR_KIB: dict[str, tuple[int, int]] = {
    "firefox": (88268, 284672),
    "chromium": (106496, 368640),
    "gimp": (46080, 182272),
    "blender": (196608, 692224),
    "inkscape": (34816, 151552),
    "vlc": (15360, 67584),
    "ffmpeg": (14336, 45056),
    "rust": (94208, 389120),
    "go": (69632, 245760),
    "gcc": (51200, 198656),
    "nodejs": (16384, 61440),
    "docker": (38912, 163840),
    "python": (13312, 65536),
    "git": (7168, 36864),
    "neovim": (8192, 30720),
    "vim": (4096, 14336),
    "xfce4": (18432, 72704),
    "xfce4-goodies": (12288, 49152),
    "xorg-server": (9216, 30720),
    "thunar": (3200, 14336),
    "xfce4-terminal": (1840, 7168),
    "mousepad": (1420, 5632),
    "networkmanager": (5120, 22528),
    "openssh": (1640, 6400),
    "shelly": (2450, 9600),
}


def format_size_kib(kib: float) -> str:
    if kib >= 1024 * 1024:
        return f"{kib / (1024 * 1024):.2f} GiB"
    if kib >= 1024:
        return f"{kib / 1024:.1f} MiB"
    return f"{max(0, int(round(kib)))} KiB"


def format_duration(sec: float) -> str:
    s = max(0, int(math.ceil(sec)))
    if s >= 3600:
        h = s // 3600
        m = (s % 3600) // 60
        return f"{h}h {m:02d}m {s % 60:02d}s"
    if s >= 60:
        m = s // 60
        return f"{m}m {s % 60:02d}s"
    return f"{s}s"


@dataclass
class InstallerPackageTask:
    name: str
    version: str
    repo: str
    description: str
    download_kb: int
    installed_kb: int
    depends: list[str]
    reason: str  # "explicit" | "dependency" | "base" | "desktop" | "boot" | "filesystem"
    status: str = "pending"  # pending | downloading | downloaded | installing | installed | failed | skipped
    downloaded_kb: float = 0.0
    installed_progress_kb: float = 0.0
    download_duration_sec: float = 0.0
    install_duration_sec: float = 0.0
    elapsed_download_sec: float = 0.0
    elapsed_install_sec: float = 0.0
    retries: int = 0
    error: str = ""
    already_in_db: bool = False

    def to_dict(self) -> dict[str, Any]:
        dl_pct = 100.0 if self.download_kb <= 0 else min(100.0, (self.downloaded_kb / self.download_kb) * 100.0)
        inst_pct = 100.0 if self.installed_kb <= 0 else min(100.0, (self.installed_progress_kb / self.installed_kb) * 100.0)
        return {
            "name": self.name,
            "version": self.version,
            "repo": self.repo,
            "description": self.description,
            "downloadKb": self.download_kb,
            "downloadSize": format_size_kib(self.download_kb),
            "installedKb": self.installed_kb,
            "installedSize": format_size_kib(self.installed_kb),
            "depends": list(self.depends),
            "reason": self.reason,
            "status": self.status,
            "downloadedKb": round(self.downloaded_kb, 1),
            "downloadPct": round(dl_pct, 1),
            "installPct": round(inst_pct, 1),
            "downloadDurationSec": round(self.download_duration_sec, 2),
            "installDurationSec": round(self.install_duration_sec, 2),
            "retries": self.retries,
            "error": self.error,
            "alreadyInDb": self.already_in_db,
        }


class ArchInstallerController:
    """Stateful, non-blocking simulated Arch Linux installer integrated with ArchOSKernel."""

    def __init__(self, kernel: ArchOSKernel) -> None:
        self.kernel = kernel
        self.config: dict[str, Any] = {
            # System
            "hostname": "archlinux",
            "username": "archuser",
            "userPassword": "arch",
            "rootPassword": "root",
            "timezone": "UTC",
            "locale": "en_US.UTF-8",
            "keymap": "us",
            "arch": "x86_64",
            # Boot
            "bootMode": "uefi",
            "bootloader": "grub",
            "kernel": "linux",
            "enableOsProber": False,
            "kernelParams": "quiet loglevel=3",
            # Filesystem
            "filesystem": "btrfs",
            "swapMode": "zram",
            "swapSizeGb": 4,
            "rootSizeGb": 48,
            "separateHome": True,
            "homeSizeGb": 80,
            "diskDevice": "/dev/vda",
            "targetRoot": "/mnt",
            # Desktop
            "desktop": "xfce",
            # Additional packages
            "selectedPackages": ["git", "neovim", "htop", "curl", "fastfetch"],
            # Speed & reliability preferences
            "downloadSpeedPreset": "average",
            "customDownloadKibS": 5120.0,
            "installSpeedPreset": "average",
            "customInstallKibS": 49152.0,
            "simulateFailures": False,
        }

        # Runtime state
        self.phase: str = "idle"  # idle | partitioning | downloading | installing | configuring | hooks | completed | cancelled | failed
        self.tasks: list[InstallerPackageTask] = []
        self.current_index: int = -1
        self.current_speed_kib_s: float = 0.0
        self.logs: list[str] = []
        self.phase_elapsed_sec: float = 0.0
        self.total_elapsed_sec: float = 0.0
        self.sim_download_elapsed_sec: float = 0.0
        self.sim_install_elapsed_sec: float = 0.0
        self.substep_index: int = 0
        self.substep_label: str = ""
        self.error_message: str = ""
        self.failed_package: str = ""
        self._injected_failure_once: bool = False
        self._failure_triggered_pkgs: set[str] = set()
        self.generated_files: list[str] = []
        self.installed_db_count: int = 0
        self.rebooted_profile: dict[str, Any] | None = None
        self._tick_counter: int = 0

    # ------------------------------------------------------------------
    # Package lookup & speed helpers
    # ------------------------------------------------------------------

    def get_effective_download_kib_s(self) -> float:
        preset = str(self.config.get("downloadSpeedPreset", "average"))
        if preset == "custom":
            return max(64.0, float(self.config.get("customDownloadKibS", 5120.0)))
        return float(DOWNLOAD_SPEED_PRESETS.get(preset, DOWNLOAD_SPEED_PRESETS["average"])["kib_s"])

    def get_effective_install_kib_s(self) -> float:
        preset = str(self.config.get("installSpeedPreset", "average"))
        if preset == "custom":
            return max(512.0, float(self.config.get("customInstallKibS", 49152.0)))
        return float(INSTALL_SPEED_PRESETS.get(preset, INSTALL_SPEED_PRESETS["average"])["kib_s"])

    def _lookup_spec(self, name: str) -> PackageSpec | None:
        base_spec = self.kernel.repo_mgr.packages.get(name) or self.kernel.pkg_db.synced_catalog.get(name)
        extra_spec = INSTALLER_EXTRA_SPECS.get(name)
        spec = base_spec or extra_spec
        if spec is None:
            return None
        dl_kb = spec.download_size
        inst_kb = spec.installed_size
        if name in REALISTIC_SIZE_FLOOR_KIB:
            fl_dl, fl_inst = REALISTIC_SIZE_FLOOR_KIB[name]
            dl_kb = max(dl_kb, fl_dl)
            inst_kb = max(inst_kb, fl_inst)
        elif extra_spec is not None:
            dl_kb = max(dl_kb, extra_spec.download_size)
            inst_kb = max(inst_kb, extra_spec.installed_size)
        if dl_kb == spec.download_size and inst_kb == spec.installed_size:
            return spec
        return PackageSpec(
            name=spec.name,
            version=spec.version,
            description=spec.description,
            repo=spec.repo,
            arch=spec.arch,
            depends=spec.depends,
            optdepends=spec.optdepends,
            conflicts=spec.conflicts,
            provides=spec.provides,
            groups=spec.groups,
            installed_size=inst_kb,
            download_size=dl_kb,
            license=spec.license,
            maintainer=spec.maintainer,
            url=spec.url,
            category=spec.category,
            commands=spec.commands,
            files=spec.files,
            services=spec.services,
        )

    def _estimate_pkg_durations(self, dl_kb: int, inst_kb: int) -> tuple[float, float]:
        dl_rate = self.get_effective_download_kib_s()
        inst_rate = self.get_effective_install_kib_s()
        # Believable non-identical durations driven by actual package size + unpack/hook overhead
        dl_sec = max(0.25, (dl_kb / dl_rate) + 0.12)
        inst_sec = max(0.18, (inst_kb / inst_rate) + 0.15)
        return dl_sec, inst_sec

    def _get_desktop_info(self) -> dict[str, Any]:
        de_id = str(self.config.get("desktop", "xfce"))
        for de in DESKTOP_ENVIRONMENTS:
            if de["id"] == de_id:
                return de
        return DESKTOP_ENVIRONMENTS[0]

    def _get_bootloader_info(self) -> dict[str, Any]:
        bl_id = str(self.config.get("bootloader", "grub"))
        for bl in BOOTLOADERS:
            if bl["id"] == bl_id:
                return bl
        return BOOTLOADERS[0]

    def _get_fs_info(self) -> dict[str, str]:
        fs_id = str(self.config.get("filesystem", "btrfs"))
        for fs in FILESYSTEMS:
            if fs["id"] == fs_id:
                return fs
        return FILESYSTEMS[0]

    def build_partition_layout(self) -> list[dict[str, Any]]:
        dev = str(self.config.get("diskDevice", "/dev/vda"))
        boot_mode = str(self.config.get("bootMode", "uefi"))
        fs_id = str(self.config.get("filesystem", "btrfs"))
        swap_mode = str(self.config.get("swapMode", "zram"))
        swap_gb = max(1, int(self.config.get("swapSizeGb", 4)))
        root_gb = max(12, int(self.config.get("rootSizeGb", 48)))
        sep_home = bool(self.config.get("separateHome", True))
        home_gb = max(8, int(self.config.get("homeSizeGb", 80)))

        parts: list[dict[str, Any]] = []
        pnum = 1
        if boot_mode == "uefi":
            parts.append({"device": f"{dev}{pnum}", "mount": "/boot", "fs": "fat32", "size": "512 MiB", "flags": "esp, boot"})
        else:
            parts.append({"device": f"{dev}{pnum}", "mount": "(bios_grub)", "fs": "raw", "size": "8 MiB", "flags": "bios_grub"})
        pnum += 1
        if swap_mode == "partition":
            parts.append({"device": f"{dev}{pnum}", "mount": "[SWAP]", "fs": "linux-swap", "size": f"{swap_gb} GiB", "flags": "swap"})
            pnum += 1
        parts.append({
            "device": f"{dev}{pnum}",
            "mount": "/",
            "fs": fs_id,
            "size": f"{root_gb} GiB",
            "flags": "subvols: @, @var, @snapshots" if fs_id == "btrfs" else "root",
        })
        pnum += 1
        if sep_home:
            parts.append({
                "device": f"{dev}{pnum}",
                "mount": "/home",
                "fs": fs_id,
                "size": f"{home_gb} GiB",
                "flags": "subvol: @home" if fs_id == "btrfs" else "home",
            })
        return parts

    # ------------------------------------------------------------------
    # Dependency Resolution & Conflict Detection
    # ------------------------------------------------------------------

    def resolve_plan(self) -> dict[str, Any]:
        """Resolve all base, boot, filesystem, DE, and user-selected packages in topological order."""
        roots: list[tuple[str, str]] = []  # (pkg_name, reason)

        kernel_pkg = str(self.config.get("kernel", "linux"))
        for base_pkg in ("base", kernel_pkg, "linux-firmware", "sudo", "nano"):
            roots.append((base_pkg, "base"))

        boot_mode = str(self.config.get("bootMode", "uefi"))
        bl = self._get_bootloader_info()
        for bpkg in bl["packages"]:
            if bpkg == "efibootmgr" and boot_mode != "uefi":
                continue
            roots.append((bpkg, "boot"))
        if boot_mode == "uefi":
            roots.append(("dosfstools", "boot"))
        if self.config.get("enableOsProber") and bl["id"] == "grub":
            roots.append(("os-prober", "boot"))

        fs_info = self._get_fs_info()
        roots.append((fs_info["tool"], "filesystem"))
        if self.config.get("swapMode") == "zram":
            roots.append(("zram-generator", "filesystem"))

        de_info = self._get_desktop_info()
        for dpkg in de_info["packages"]:
            roots.append((dpkg, "desktop"))

        for upkg in self.config.get("selectedPackages") or []:
            if upkg:
                roots.append((str(upkg).strip(), "explicit"))

        ordered_names: list[str] = []
        reason_map: dict[str, str] = {}
        visiting: set[str] = set()
        visited: set[str] = set()
        missing: list[str] = []

        def visit(name: str, reason: str) -> None:
            if name not in reason_map or (reason_map[name] == "dependency" and reason != "dependency"):
                reason_map[name] = reason
            if name in visited:
                return
            if name in visiting:
                return
            spec = self._lookup_spec(name)
            if spec is None:
                if name not in missing:
                    missing.append(name)
                return
            visiting.add(name)
            for dep in spec.depends:
                visit(dep, "dependency")
            visiting.remove(name)
            visited.add(name)
            ordered_names.append(name)

        for rname, rreason in roots:
            visit(rname, rreason)

        # Detect conflicts among resolved packages
        resolved_set = set(ordered_names)
        conflicts: list[str] = []
        seen_pairs: set[tuple[str, str]] = set()
        for name in ordered_names:
            spec = self._lookup_spec(name)
            if not spec:
                continue
            for c in spec.conflicts:
                if c in resolved_set:
                    pair = (min(name, c), max(name, c))
                    if pair not in seen_pairs:
                        seen_pairs.add(pair)
                        conflicts.append(f"{pair[0]} conflicts with {pair[1]}")

        tasks: list[InstallerPackageTask] = []
        total_dl_kb = 0
        total_inst_kb = 0
        est_dl_sec = 0.0
        est_inst_sec = 0.0
        dep_only: list[str] = []

        for name in ordered_names:
            spec = self._lookup_spec(name)
            if not spec:
                continue
            reason = reason_map.get(name, "dependency")
            if reason == "dependency":
                dep_only.append(name)
            dl_sec, inst_sec = self._estimate_pkg_durations(spec.download_size, spec.installed_size)
            total_dl_kb += spec.download_size
            total_inst_kb += spec.installed_size
            est_dl_sec += dl_sec
            est_inst_sec += inst_sec
            tasks.append(
                InstallerPackageTask(
                    name=spec.name,
                    version=spec.version,
                    repo=spec.repo,
                    description=spec.description,
                    download_kb=spec.download_size,
                    installed_kb=spec.installed_size,
                    depends=list(spec.depends),
                    reason=reason,
                    download_duration_sec=dl_sec,
                    install_duration_sec=inst_sec,
                    already_in_db=self.kernel.pkg_db.is_installed(spec.name),
                )
            )

        # Include partitioning (~1.8s), configuration (~1.6s), and hooks (~2.4s)
        overhead_sec = 5.8
        return {
            "tasks": tasks,
            "packageCount": len(tasks),
            "explicitCount": sum(1 for t in tasks if t.reason != "dependency"),
            "dependencyCount": len(dep_only),
            "additionalDependencies": dep_only,
            "conflicts": conflicts,
            "missing": missing,
            "totalDownloadKb": total_dl_kb,
            "totalDownloadSize": format_size_kib(total_dl_kb),
            "totalInstalledKb": total_inst_kb,
            "totalInstalledSize": format_size_kib(total_inst_kb),
            "estDownloadSec": round(est_dl_sec, 2),
            "estInstallSec": round(est_inst_sec, 2),
            "estTotalSec": round(est_dl_sec + est_inst_sec + overhead_sec, 2),
            "estTotalFormatted": format_duration(est_dl_sec + est_inst_sec + overhead_sec),
        }

    # ------------------------------------------------------------------
    # Configuration Updates
    # ------------------------------------------------------------------

    def update_config(self, updates: dict[str, Any]) -> None:
        if self.is_running():
            return
        for k, v in updates.items():
            if k not in self.config:
                continue
            if k == "hostname":
                cleaned = "".join(ch for ch in str(v).strip() if ch.isalnum() or ch in "-_")
                self.config[k] = cleaned or "archlinux"
            elif k == "username":
                cleaned = "".join(ch for ch in str(v).strip().lower() if ch.isalnum() or ch in "-_")
                self.config[k] = cleaned or "archuser"
            elif k in ("swapSizeGb", "rootSizeGb", "homeSizeGb"):
                try:
                    self.config[k] = max(1, min(2048, int(v)))
                except Exception:
                    pass
            elif k in ("customDownloadKibS", "customInstallKibS"):
                try:
                    self.config[k] = max(64.0, float(v))
                except Exception:
                    pass
            elif k == "selectedPackages" and isinstance(v, list):
                dedup: list[str] = []
                for item in v:
                    s = str(item).strip()
                    if s and s not in dedup:
                        dedup.append(s)
                self.config[k] = dedup
            else:
                self.config[k] = v

        # Auto-adjust bootloader if user switched to BIOS with a UEFI-only bootloader
        if self.config.get("bootMode") == "bios" and self.config.get("bootloader") in ("systemd-boot", "refind"):
            self.config["bootloader"] = "grub"

    def toggle_package(self, pkg_name: str) -> None:
        if self.is_running():
            return
        cur = list(self.config.get("selectedPackages") or [])
        if pkg_name in cur:
            cur.remove(pkg_name)
        else:
            cur.append(pkg_name)
        self.config["selectedPackages"] = cur

    def toggle_category(self, category_id: str) -> None:
        if self.is_running():
            return
        cat = next((c for c in PACKAGE_CATEGORIES if c["id"] == category_id), None)
        if not cat:
            return
        cur = list(self.config.get("selectedPackages") or [])
        # Exclude iptables-nft from bulk toggle to avoid accidental conflict if iptables is present
        pkgs = [p for p in cat["packages"] if p != "iptables-nft"]
        if all(p in cur for p in pkgs):
            cur = [p for p in cur if p not in pkgs]
        else:
            for p in pkgs:
                if p not in cur:
                    cur.append(p)
        self.config["selectedPackages"] = cur

    # ------------------------------------------------------------------
    # Lifecycle & State Machine
    # ------------------------------------------------------------------

    def is_running(self) -> bool:
        return self.phase in ("partitioning", "downloading", "installing", "configuring", "hooks")

    def _log(self, msg: str) -> None:
        ts = time.strftime("%H:%M:%S")
        self.logs.append(f"[{ts}] {msg}")
        if len(self.logs) > 600:
            self.logs = self.logs[-600:]

    def start_install(self) -> tuple[bool, str]:
        if self.is_running():
            return False, "Installation is already in progress."

        plan = self.resolve_plan()
        if plan["missing"]:
            self.phase = "failed"
            self.error_message = f"Missing dependencies/packages: {', '.join(plan['missing'])}"
            self._log(f"error: {self.error_message}")
            return False, self.error_message
        if plan["conflicts"]:
            self.phase = "failed"
            self.error_message = f"Unresolvable package conflicts: {'; '.join(plan['conflicts'])}"
            self._log(f"error: {self.error_message}")
            return False, self.error_message

        self.tasks = plan["tasks"]
        self.current_index = -1
        self.current_speed_kib_s = 0.0
        self.logs = []
        self.phase_elapsed_sec = 0.0
        self.total_elapsed_sec = 0.0
        self.sim_download_elapsed_sec = 0.0
        self.sim_install_elapsed_sec = 0.0
        self.substep_index = 0
        self.substep_label = "Preparing disk layout..."
        self.error_message = ""
        self.failed_package = ""
        self._failure_triggered_pkgs = set()
        self.generated_files = []
        self.installed_db_count = 0
        self.rebooted_profile = None
        self.phase = "partitioning"

        de = self._get_desktop_info()
        self._log("============================================================")
        self._log("ArchOS System Installer (archinstall 3.0.2-archos)")
        self._log(f"Target root: {self.config['targetRoot']} (shared ephemeral VFS)")
        self._log(
            f"Profile: {de['name']} | Host: {self.config['hostname']} | User: {self.config['username']} | "
            f"FS: {self.config['filesystem']} | Boot: {self.config['bootMode'].upper()}/{self.config['bootloader']}"
        )
        self._log(
            f"Packages ({len(self.tasks)}): {plan['totalDownloadSize']} download, "
            f"{plan['totalInstalledSize']} installed, est. {plan['estTotalFormatted']}"
        )
        self._log(
            f"Speed limits: Download {format_size_kib(self.get_effective_download_kib_s())}/s | "
            f"Install {format_size_kib(self.get_effective_install_kib_s())}/s"
        )
        self._log(":: Partitioning and formatting simulated block device...")
        return True, "Installation started."

    def cancel_install(self) -> None:
        if self.is_running() or self.phase == "failed":
            self.phase = "cancelled"
            self.current_speed_kib_s = 0.0
            self.substep_label = "Installation cancelled by user."
            self._log("warning: Installation aborted by user request (SIGINT).")
            self._write_log_file()

    def inject_download_failure(self) -> None:
        """Allow user or test to trigger a simulated mirror drop on the active download."""
        if self.phase == "downloading":
            self._injected_failure_once = True

    def retry_failed(self) -> tuple[bool, str]:
        if self.phase != "failed" or self.current_index < 0 or self.current_index >= len(self.tasks):
            return False, "No failed download to retry."
        task = self.tasks[self.current_index]
        task.retries += 1
        task.status = "downloading"
        task.error = ""
        self.error_message = ""
        self.failed_package = ""
        self.phase = "downloading"
        self._log(f":: Switching mirror (geo.mirror.pkgbuild.com -> arch.mirror.constant.com)...")
        self._log(f":: Retrying {task.name}-{task.version}-{self.config['arch']}.pkg.tar.zst (attempt #{task.retries + 1})...")
        return True, f"Retrying {task.name}"

    def reset_to_wizard(self) -> None:
        if self.is_running():
            return
        self.phase = "idle"
        self.error_message = ""
        self.failed_package = ""
        self.substep_label = ""
        self.current_speed_kib_s = 0.0

    def tick(self, dt: float) -> bool:
        """Advance the simulated installation by ``dt`` seconds. Returns True if state changed."""
        if not self.is_running():
            return False
        dt = max(0.01, min(dt, 5.0))
        self._tick_counter += 1
        self.total_elapsed_sec += dt
        self.phase_elapsed_sec += dt

        if self.phase == "partitioning":
            return self._tick_partitioning()
        if self.phase == "downloading":
            return self._tick_downloading(dt)
        if self.phase == "installing":
            return self._tick_installing(dt)
        if self.phase == "configuring":
            return self._tick_configuring()
        if self.phase == "hooks":
            return self._tick_hooks()
        return False

    def _tick_partitioning(self) -> bool:
        parts = self.build_partition_layout()
        steps = [
            (0.35, f"Creating {'GPT' if self.config['bootMode'] == 'uefi' else 'MBR'} partition table on {self.config['diskDevice']}"),
            (0.85, f"Formatting {len(parts)} simulated partition(s) ({self.config['filesystem']})"),
            (1.30, f"Mounting target filesystem hierarchy at {self.config['targetRoot']}"),
            (1.75, "Synchronizing package databases (core, extra, multilib)..."),
        ]
        while self.substep_index < len(steps) and self.phase_elapsed_sec >= steps[self.substep_index][0]:
            label = steps[self.substep_index][1]
            self.substep_label = label
            self._log(f"  -> {label}")
            if self.substep_index == 2:
                self._create_target_root_dirs()
            self.substep_index += 1

        if self.substep_index >= len(steps):
            self.phase = "downloading"
            self.phase_elapsed_sec = 0.0
            self.substep_index = 0
            self.current_index = 0
            self._log(":: Retrieving packages...")
            if self.tasks:
                self.tasks[0].status = "downloading"
                self.substep_label = f"Retrieving {self.tasks[0].name}-{self.tasks[0].version}"
        return True

    def _tick_downloading(self, dt: float) -> bool:
        if not self.tasks or self.current_index >= len(self.tasks):
            self._begin_installing_phase()
            return True

        task = self.tasks[self.current_index]
        if task.status != "downloading":
            task.status = "downloading"

        # Deterministic gentle throughput jitter (+/- 12%) for believable live speed readings
        base_rate = self.get_effective_download_kib_s()
        wave = math.sin(self._tick_counter * 0.75 + self.current_index * 1.3) * 0.12
        live_rate = max(32.0, base_rate * (1.0 + wave))
        self.current_speed_kib_s = live_rate
        self.sim_download_elapsed_sec += dt

        # Check simulated mirror failure (either explicit inject or optional setting once at ~40% of 3rd package)
        should_fail = self._injected_failure_once or (
            bool(self.config.get("simulateFailures"))
            and self.current_index == min(2, len(self.tasks) - 1)
            and task.name not in self._failure_triggered_pkgs
            and task.download_kb > 0
            and (task.downloaded_kb / task.download_kb) >= 0.35
        )
        if should_fail:
            self._injected_failure_once = False
            self._failure_triggered_pkgs.add(task.name)
            task.status = "failed"
            task.error = "Connection timed out from mirror (HTTP 503)"
            self.phase = "failed"
            self.failed_package = task.name
            self.current_speed_kib_s = 0.0
            self.error_message = f"Failed to retrieve {task.name}-{task.version}.pkg.tar.zst: {task.error}"
            self.substep_label = f"Download failed: {task.name}"
            self._log(f"error: failed retrieving file '{task.name}-{task.version}-{self.config['arch']}.pkg.tar.zst': {task.error}")
            self._write_log_file()
            return True

        remaining_dt = dt
        while remaining_dt > 0 and self.current_index < len(self.tasks):
            task = self.tasks[self.current_index]
            task.status = "downloading"
            need_kb = max(0.0, float(task.download_kb) - task.downloaded_kb)
            can_kb = live_rate * remaining_dt
            if can_kb >= need_kb:
                used_dt = need_kb / live_rate if live_rate > 0 else remaining_dt
                task.downloaded_kb = float(task.download_kb)
                task.elapsed_download_sec += used_dt
                task.status = "downloaded"
                self._cache_pkg_tarball(task)
                self._log(
                    f"  [{self.current_index + 1}/{len(self.tasks)}] "
                    f"{task.name}-{task.version}-{self.config['arch']}.pkg.tar.zst  "
                    f"({format_size_kib(task.download_kb)})"
                )
                remaining_dt -= used_dt
                self.current_index += 1
                if self.current_index < len(self.tasks):
                    nxt = self.tasks[self.current_index]
                    nxt.status = "downloading"
                    self.substep_label = f"Retrieving {nxt.name}-{nxt.version}"
                else:
                    self._begin_installing_phase()
                    break
            else:
                task.downloaded_kb += can_kb
                task.elapsed_download_sec += remaining_dt
                self.substep_label = f"Retrieving {task.name}-{task.version}"
                remaining_dt = 0.0
        return True

    def _begin_installing_phase(self) -> None:
        self.phase = "installing"
        self.phase_elapsed_sec = 0.0
        self.current_index = 0
        self.current_speed_kib_s = 0.0
        self._log(":: Checking package integrity (SHA-256 & PGP keys)...")
        self._log(":: Checking for file conflicts...")
        self._log(":: Processing package changes...")
        self._log(":: Installing packages...")
        if self.tasks:
            self.tasks[0].status = "installing"
            self.substep_label = f"[1/{len(self.tasks)}] Installing {self.tasks[0].name}"

    def _tick_installing(self, dt: float) -> bool:
        if not self.tasks or self.current_index >= len(self.tasks):
            self._begin_configuring_phase()
            return True

        inst_rate = self.get_effective_install_kib_s()
        self.sim_install_elapsed_sec += dt
        remaining_dt = dt
        total = len(self.tasks)

        while remaining_dt > 0 and self.current_index < total:
            task = self.tasks[self.current_index]
            task.status = "installing"
            need_kb = max(0.0, float(task.installed_kb) - task.installed_progress_kb)
            can_kb = inst_rate * remaining_dt
            if can_kb >= need_kb:
                used_dt = need_kb / inst_rate if inst_rate > 0 else remaining_dt
                task.installed_progress_kb = float(task.installed_kb)
                task.elapsed_install_sec += used_dt
                self._commit_package_to_vfs_and_db(task)
                task.status = "installed"
                tag = " (reused/updated)" if task.already_in_db else ""
                self._log(f"  [{self.current_index + 1}/{total}] Installing {task.name} ({task.version}){tag}")
                remaining_dt -= used_dt
                self.current_index += 1
                if self.current_index < total:
                    nxt = self.tasks[self.current_index]
                    nxt.status = "installing"
                    self.substep_label = f"[{self.current_index + 1}/{total}] Installing {nxt.name}"
                else:
                    self._begin_configuring_phase()
                    break
            else:
                task.installed_progress_kb += can_kb
                task.elapsed_install_sec += remaining_dt
                self.substep_label = f"[{self.current_index + 1}/{total}] Installing {task.name}"
                remaining_dt = 0.0
        return True

    def _begin_configuring_phase(self) -> None:
        self.phase = "configuring"
        self.phase_elapsed_sec = 0.0
        self.substep_index = 0
        self._log(":: Generating system configuration files...")

    def _tick_configuring(self) -> bool:
        de = self._get_desktop_info()
        steps = [
            (0.35, "Generating /etc/fstab (genfstab -U /mnt)", self._write_fstab_and_hostname),
            (0.75, f"Configuring timezone ({self.config['timezone']}), locale ({self.config['locale']}), keymap ({self.config['keymap']})", self._write_locale_and_time),
            (1.15, f"Configuring user account '{self.config['username']}' and sudoers", self._write_user_configs),
            (1.55, f"Configuring desktop environment ({de['name']}) & bootloader ({self.config['bootloader']})", self._write_boot_and_desktop_configs),
        ]
        while self.substep_index < len(steps) and self.phase_elapsed_sec >= steps[self.substep_index][0]:
            _t, label, fn = steps[self.substep_index]
            self.substep_label = label
            self._log(f"  -> {label}")
            fn()
            self.substep_index += 1

        if self.substep_index >= len(steps):
            self.phase = "hooks"
            self.phase_elapsed_sec = 0.0
            self.substep_index = 0
            self._log(":: Running post-transaction hooks...")
        return True

    def _tick_hooks(self) -> bool:
        de = self._get_desktop_info()
        dm = de["dm"]
        steps = [
            (0.45, "[1/5] Arming ConditionNeedsUpdate & reloading systemd presets..."),
            (0.95, f"[2/5] Updating linux initcpios (mkinitcpio -P {self.config['kernel']})..."),
            (1.45, f"[3/5] Installing bootloader ({self.config['bootloader']}) for {self.config['bootMode'].upper()}..."),
            (1.90, f"[4/5] Enabling services: NetworkManager{f', {dm}' if dm else ''}, systemd-timesyncd..."),
            (2.35, "[5/5] Updating desktop MIME database & icon theme caches..."),
        ]
        while self.substep_index < len(steps) and self.phase_elapsed_sec >= steps[self.substep_index][0]:
            label = steps[self.substep_index][1]
            self.substep_label = label
            self._log(f"  {label}")
            self.substep_index += 1

        if self.substep_index >= len(steps):
            self._write_manifest()
            self._write_log_file()
            self.phase = "completed"
            self.substep_label = "Installation completed successfully."
            self._log(":: Installation complete! Target root ready at " + str(self.config["targetRoot"]))
        return True

    # ------------------------------------------------------------------
    # Shared Ephemeral VFS & Package Database Integration
    # ------------------------------------------------------------------

    def _target_root(self) -> str:
        raw = str(self.config.get("targetRoot", "/mnt")).strip() or "/mnt"
        return "/" if raw == "/" else raw.rstrip("/")

    def _vfs_write(self, path: str, content: str, mode: int = 0o644) -> None:
        parent = path.rsplit("/", 1)[0] or "/"
        self.kernel.vfs.makedirs(parent, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.kernel.vfs.write_file(path, content, mode=mode, uid=0, gid=0, bypass_perm=True)
        if path not in self.generated_files:
            self.generated_files.append(path)

    def _create_target_root_dirs(self) -> None:
        root = self._target_root()
        for rel in (
            "etc",
            "etc/pacman.d",
            "etc/default",
            "etc/systemd/system/multi-user.target.wants",
            "etc/sudoers.d",
            "usr/bin",
            "usr/lib",
            "usr/share/applications",
            "var/lib/pacman/local",
            "var/cache/pacman/pkg",
            "var/log",
            "home",
            f"home/{self.config['username']}",
            f"home/{self.config['username']}/Desktop",
            "boot",
            "boot/grub",
            "boot/loader/entries",
            "opt",
            "root",
            "tmp",
        ):
            self.kernel.vfs.makedirs(f"{root}/{rel}", mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)

    def _cache_pkg_tarball(self, task: InstallerPackageTask) -> None:
        root = self._target_root()
        fname = f"{task.name}-{task.version}-{self.config['arch']}.pkg.tar.zst"
        self.kernel.vfs.makedirs(f"{root}/var/cache/pacman/pkg", mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.kernel.vfs.write_file(
            f"{root}/var/cache/pacman/pkg/{fname}",
            f"# ArchOS simulated package archive: {task.name} {task.version} ({task.download_kb} KiB)\n",
            mode=0o644,
            uid=0,
            gid=0,
            bypass_perm=True,
        )

    def _commit_package_to_vfs_and_db(self, task: InstallerPackageTask) -> None:
        root = self._target_root()
        spec = self._lookup_spec(task.name)
        cmds = list(spec.commands) if spec else []
        extra_files = dict(spec.files) if spec else {}

        # Write target root /mnt/var/lib/pacman/local/<pkg>-<ver>/desc
        target_pkg_dir = f"{root}/var/lib/pacman/local/{task.name}-{task.version}"
        self.kernel.vfs.makedirs(target_pkg_dir, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.kernel.vfs.write_file(
            f"{target_pkg_dir}/desc",
            f"%NAME%\n{task.name}\n\n%VERSION%\n{task.version}\n\n%DESC%\n{task.description}\n\n%SIZE%\n{task.installed_kb * 1024}\n",
            mode=0o644,
            uid=0,
            gid=0,
            bypass_perm=True,
        )

        # Write executable stubs into target root /mnt/usr/bin/*
        for cmd in cmds:
            self.kernel.vfs.write_file(
                f"{root}/usr/bin/{cmd}",
                f"#!/usr/bin/archos-exec\n# package={task.name} version={task.version} command={cmd}\n",
                mode=0o755,
                uid=0,
                gid=0,
                bypass_perm=True,
            )

        # Record into the shared ArchOS PackageDatabase (avoiding duplicates!)
        if not self.kernel.pkg_db.is_installed(task.name):
            installed_files: list[str] = []
            for cmd in cmds:
                bin_path = f"/usr/bin/{cmd}"
                if not self.kernel.vfs.exists(bin_path):
                    self.kernel.vfs.write_file(
                        bin_path,
                        f"#!/usr/bin/archos-exec\n# package={task.name} version={task.version} command={cmd}\n",
                        mode=0o755,
                        uid=0,
                        gid=0,
                        bypass_perm=True,
                    )
                installed_files.append(bin_path)
            for fpath, fcontent in extra_files.items():
                parent = fpath.rsplit("/", 1)[0] or "/"
                self.kernel.vfs.makedirs(parent, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
                if not self.kernel.vfs.exists(fpath):
                    self.kernel.vfs.write_file(fpath, fcontent, mode=0o644, uid=0, gid=0, bypass_perm=True)
                installed_files.append(fpath)
                # Mirror into target root as well
                tpath = f"{root}{fpath}" if fpath.startswith("/") else f"{root}/{fpath}"
                tparent = tpath.rsplit("/", 1)[0] or "/"
                self.kernel.vfs.makedirs(tparent, mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
                self.kernel.vfs.write_file(tpath, fcontent, mode=0o644, uid=0, gid=0, bypass_perm=True)

            inst_pkg = InstalledPackage(
                name=task.name,
                version=task.version,
                description=task.description,
                repo=task.repo,
                arch=str(self.config.get("arch", "x86_64")),
                depends=list(task.depends),
                optdepends=list(spec.optdepends) if spec else [],
                conflicts=list(spec.conflicts) if spec else [],
                provides=list(spec.provides) if spec else [],
                groups=list(spec.groups) if spec else [],
                installed_size=task.installed_kb,
                license=spec.license if spec else "GPL-3.0-or-later",
                maintainer=spec.maintainer if spec else "ArchOS Maintainers",
                url=spec.url if spec else "https://archlinux.org/",
                install_reason="dependency" if task.reason == "dependency" else "explicit",
                install_date=time.strftime("%Y-%m-%d %H:%M:%S"),
                files=sorted(set(installed_files)),
                commands=cmds,
            )
            self.kernel.pkg_db.record_install(inst_pkg)
            self.installed_db_count += 1

    def _write_fstab_and_hostname(self) -> None:
        root = self._target_root()
        host = str(self.config["hostname"])
        parts = self.build_partition_layout()
        fstab_lines = ["# Static information about the filesystems. Generated by archinstall.", "# <file system> <dir> <type> <options> <dump> <pass>"]
        for p in parts:
            if p["mount"].startswith("("):
                continue
            uuid = hashlib.sha256(f"{host}:{p['device']}:{p['mount']}".encode()).hexdigest()[:16]
            opts = "defaults,noatime,compress=zstd" if p["fs"] == "btrfs" else ("defaults" if p["fs"] == "linux-swap" else "rw,relatime")
            if p["fs"] == "btrfs" and p["mount"] == "/":
                opts += ",subvol=@"
            elif p["fs"] == "btrfs" and p["mount"] == "/home":
                opts += ",subvol=@home"
            fstab_lines.append(f"UUID={uuid}  {p['mount']}  {p['fs']}  {opts}  0  {'1' if p['mount'] == '/' else '0'}")
        if self.config["swapMode"] == "swapfile":
            fstab_lines.append("/swapfile  none  swap  defaults  0  0")
        self._vfs_write(f"{root}/etc/fstab", "\n".join(fstab_lines) + "\n")
        self._vfs_write(f"{root}/etc/hostname", f"{host}\n")
        self._vfs_write(
            f"{root}/etc/hosts",
            f"127.0.0.1\tlocalhost\n::1\t\tlocalhost\n127.0.1.1\t{host}.localdomain\t{host}\n",
        )
        self._vfs_write(
            f"{root}/etc/os-release",
            'NAME="Arch Linux (ArchOS)"\nPRETTY_NAME="ArchOS Linux (Installed)"\nID=arch\nBUILD_ID=rolling\nANSI_COLOR="38;2;23;147;209"\n',
        )

    def _write_locale_and_time(self) -> None:
        root = self._target_root()
        loc = str(self.config["locale"])
        tz = str(self.config["timezone"])
        km = str(self.config["keymap"])
        self._vfs_write(f"{root}/etc/locale.gen", f"# Generated by archinstall\n{loc} UTF-8\n")
        self._vfs_write(f"{root}/etc/locale.conf", f"LANG={loc}\n")
        self._vfs_write(f"{root}/etc/vconsole.conf", f"KEYMAP={km}\n")
        self._vfs_write(f"{root}/etc/timezone", f"{tz}\n")
        self._vfs_write(
            f"{root}/etc/mkinitcpio.conf",
            f"MODULES=({'btrfs' if self.config['filesystem'] == 'btrfs' else ''})\n"
            "BINARIES=()\nFILES=()\n"
            "HOOKS=(base udev autodetect microcode modconf kms keyboard keymap consolefont block filesystems fsck)\n",
        )
        if self.config["swapMode"] == "zram":
            self._vfs_write(
                f"{root}/etc/systemd/zram-generator.conf",
                f"[zram0]\nzram-size = min(ram / 2, {int(self.config['swapSizeGb']) * 1024})\ncompression-algorithm = zstd\n",
            )

    def _write_user_configs(self) -> None:
        root = self._target_root()
        uname = str(self.config["username"])
        # Store only simulated hash markers (never plaintext passwords)
        u_hash = hashlib.sha256(f"archos:{uname}:{self.config.get('userPassword', '')}".encode()).hexdigest()[:24]
        r_hash = hashlib.sha256(f"archos:root:{self.config.get('rootPassword', '')}".encode()).hexdigest()[:24]
        self._vfs_write(
            f"{root}/etc/passwd",
            f"root:x:0:0:root:/root:/bin/bash\n{uname}:x:1000:1000:{uname}:/home/{uname}:/bin/bash\n",
        )
        self._vfs_write(
            f"{root}/etc/shadow.sim",
            f"root:$6$sim${r_hash}:19900:0:99999:7:::\n{uname}:$6$sim${u_hash}:19900:0:99999:7:::\n",
            mode=0o600,
        )
        self._vfs_write(f"{root}/etc/sudoers.d/10-wheel", "%wheel ALL=(ALL:ALL) ALL\n", mode=0o440)
        self._vfs_write(
            f"{root}/home/{uname}/.bashrc",
            f'# ~/.bashrc — generated by archinstall\nexport LANG={self.config["locale"]}\nPS1="[\\u@\\h \\W]\\$ "\n',
        )
        de = self._get_desktop_info()
        if de["session_cmd"]:
            self._vfs_write(
                f"{root}/home/{uname}/.xinitrc",
                f"#!/bin/sh\n# Auto-generated for {de['name']}\nexec {de['session_cmd']}\n",
                mode=0o755,
            )

    def _write_boot_and_desktop_configs(self) -> None:
        root = self._target_root()
        bl = str(self.config["bootloader"])
        kpkg = str(self.config["kernel"])
        kparams = str(self.config["kernelParams"])
        de = self._get_desktop_info()

        self._vfs_write(f"{root}/boot/vmlinuz-{kpkg}", f"# Simulated Arch kernel image ({kpkg})\n")
        self._vfs_write(f"{root}/boot/initramfs-{kpkg}.img", f"# Simulated initramfs ({kpkg})\n")

        if bl == "grub":
            self._vfs_write(
                f"{root}/etc/default/grub",
                f'GRUB_DEFAULT=0\nGRUB_TIMEOUT=5\nGRUB_DISTRIBUTOR="ArchOS"\n'
                f'GRUB_CMDLINE_LINUX_DEFAULT="{kparams}"\n'
                f'GRUB_DISABLE_OS_PROBER={"false" if self.config["enableOsProber"] else "true"}\n',
            )
            self._vfs_write(
                f"{root}/boot/grub/grub.cfg",
                f"# Simulated GRUB config ({self.config['bootMode'].upper()})\n"
                f"menuentry 'ArchOS Linux ({kpkg})' {{\n  linux /boot/vmlinuz-{kpkg} root={self.config['diskDevice']}2 rw {kparams}\n  initrd /boot/initramfs-{kpkg}.img\n}}\n",
            )
        elif bl == "systemd-boot":
            self._vfs_write(f"{root}/boot/loader/loader.conf", "default arch.conf\ntimeout 3\nconsole-mode max\n")
            self._vfs_write(
                f"{root}/boot/loader/entries/arch.conf",
                f"title   ArchOS Linux ({kpkg})\nlinux   /vmlinuz-{kpkg}\ninitrd  /initramfs-{kpkg}.img\noptions root={self.config['diskDevice']}2 rw {kparams}\n",
            )
        elif bl == "refind":
            self._vfs_write(
                f"{root}/boot/EFI/refind/refind.conf",
                f"timeout 5\nmenuentry \"ArchOS Linux\" {{\n  loader /vmlinuz-{kpkg}\n  initrd /initramfs-{kpkg}.img\n  options \"root={self.config['diskDevice']}2 rw {kparams}\"\n}}\n",
            )

        self._vfs_write(
            f"{root}/etc/pacman.conf",
            "[options]\nArchitecture = " + str(self.config["arch"]) + "\nColor\nParallelDownloads = 5\n\n[core]\nInclude = /etc/pacman.d/mirrorlist\n\n[extra]\nInclude = /etc/pacman.d/mirrorlist\n\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n",
        )
        self._vfs_write(
            f"{root}/etc/pacman.d/mirrorlist",
            "Server = https://geo.mirror.pkgbuild.com/$repo/os/$arch\nServer = https://arch.mirror.constant.com/$repo/os/$arch\n",
        )
        if de["dm"]:
            self._vfs_write(
                f"{root}/etc/systemd/system/display-manager.service",
                f"# Enabled display manager: {de['dm']}.service ({de['name']})\n",
            )

    def _write_manifest(self) -> None:
        root = self._target_root()
        de = self._get_desktop_info()
        manifest = {
            "installedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
            "hostname": self.config["hostname"],
            "username": self.config["username"],
            "timezone": self.config["timezone"],
            "locale": self.config["locale"],
            "keymap": self.config["keymap"],
            "arch": self.config["arch"],
            "bootMode": self.config["bootMode"],
            "bootloader": self.config["bootloader"],
            "kernel": self.config["kernel"],
            "filesystem": self.config["filesystem"],
            "swapMode": self.config["swapMode"],
            "desktop": de["id"],
            "desktopName": de["name"],
            "targetRoot": root,
            "packageCount": len(self.tasks),
            "packages": [t.name for t in self.tasks],
            "totalDownloadKb": sum(t.download_kb for t in self.tasks),
            "totalInstalledKb": sum(t.installed_kb for t in self.tasks),
            "totalElapsedSec": round(self.total_elapsed_sec, 2),
        }
        payload = json.dumps(manifest, indent=2) + "\n"
        self._vfs_write(f"{root}/etc/archinstall-manifest.json", payload)
        self._vfs_write("/etc/archinstall-last.json", payload)

    def _write_log_file(self) -> None:
        root = self._target_root()
        content = "\n".join(self.logs) + "\n"
        self.kernel.vfs.makedirs(f"{root}/var/log", mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.kernel.vfs.write_file(f"{root}/var/log/archinstall.log", content, mode=0o644, uid=0, gid=0, bypass_perm=True)
        self.kernel.vfs.makedirs("/var/log", mode=0o755, uid=0, gid=0, exist_ok=True, bypass_perm=True)
        self.kernel.vfs.write_file("/var/log/archinstall.log", content, mode=0o644, uid=0, gid=0, bypass_perm=True)

    def reboot_into_installed(self) -> dict[str, Any]:
        """Simulate rebooting into the newly installed ArchOS environment (ephemeral, no host effect)."""
        if self.phase != "completed":
            return {"ok": False, "message": "Cannot reboot: installation has not completed."}

        host = str(self.config["hostname"])
        uname = str(self.config["username"])
        de = self._get_desktop_info()

        # Apply hostname in shared kernel SystemConfig
        try:
            self.kernel.config.set_hostname(host)
        except Exception:
            self.kernel.vfs.write_file("/etc/hostname", f"{host}\n", mode=0o644, uid=0, gid=0, bypass_perm=True)

        # Ensure configured user exists in shared UserManager
        if uname not in self.kernel.users.users:
            try:
                self.kernel.users.add_user(uname, create_home=True, extra_groups=["wheel"])
                pw = str(self.config.get("userPassword", "arch"))
                if pw:
                    self.kernel.users.set_password(uname, pw)
            except Exception:
                pass

        # Apply timezone/locale files in live VFS
        self.kernel.vfs.write_file("/etc/locale.conf", f"LANG={self.config['locale']}\n", mode=0o644, uid=0, gid=0, bypass_perm=True)
        self.kernel.vfs.write_file("/etc/vconsole.conf", f"KEYMAP={self.config['keymap']}\n", mode=0o644, uid=0, gid=0, bypass_perm=True)

        profile = {
            "hostname": host,
            "username": uname,
            "desktop": de["id"],
            "desktopName": de["name"],
            "kernel": self.config["kernel"],
            "filesystem": self.config["filesystem"],
            "bootloader": self.config["bootloader"],
            "bootMode": self.config["bootMode"],
            "packageCount": len(self.tasks),
            "targetRoot": self._target_root(),
        }
        self.rebooted_profile = profile
        self._log(f":: Simulated reboot complete — active host '{host}', profile '{de['name']}'.")
        self._write_log_file()
        return {"ok": True, "profile": profile, "exitToCli": de["id"] == "minimal"}

    # ------------------------------------------------------------------
    # Action Dispatcher & Serialization
    # ------------------------------------------------------------------

    def handle_action(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = payload or {}
        if action == "updateConfig":
            updates = payload.get("updates")
            if isinstance(updates, dict):
                self.update_config(updates)
            else:
                self.update_config({k: v for k, v in payload.items() if k != "action"})
            return {"ok": True}
        if action == "togglePackage":
            self.toggle_package(str(payload.get("package", "")))
            return {"ok": True}
        if action == "toggleCategory":
            self.toggle_category(str(payload.get("category", "")))
            return {"ok": True}
        if action == "start":
            ok, msg = self.start_install()
            return {"ok": ok, "message": msg}
        if action == "tick":
            dt = float(payload.get("dt", 0.2))
            self.tick(dt)
            return {"ok": True}
        if action == "cancel":
            self.cancel_install()
            return {"ok": True}
        if action == "retry":
            ok, msg = self.retry_failed()
            return {"ok": ok, "message": msg}
        if action == "injectFailure":
            self.inject_download_failure()
            return {"ok": True}
        if action == "reset":
            self.reset_to_wizard()
            return {"ok": True}
        if action == "reboot":
            return self.reboot_into_installed()
        return {"ok": False, "message": f"Unknown installer action: {action}"}

    def _compute_progress(self) -> dict[str, Any]:
        total_pkgs = len(self.tasks)
        total_dl_kb = sum(t.download_kb for t in self.tasks)
        done_dl_kb = sum(t.downloaded_kb for t in self.tasks)
        total_inst_kb = sum(t.installed_kb for t in self.tasks)
        done_inst_kb = sum(t.installed_progress_kb for t in self.tasks)

        dl_pct = 100.0 if total_dl_kb <= 0 else min(100.0, (done_dl_kb / total_dl_kb) * 100.0)
        inst_pct = 100.0 if total_inst_kb <= 0 else min(100.0, (done_inst_kb / total_inst_kb) * 100.0)

        if self.phase == "idle":
            overall = 0.0
        elif self.phase == "partitioning":
            overall = min(5.0, (self.phase_elapsed_sec / 1.75) * 5.0)
        elif self.phase == "downloading":
            overall = 5.0 + dl_pct * 0.45
        elif self.phase == "installing":
            overall = 50.0 + inst_pct * 0.38
        elif self.phase == "configuring":
            overall = 88.0 + min(6.0, (self.phase_elapsed_sec / 1.55) * 6.0)
        elif self.phase == "hooks":
            overall = 94.0 + min(6.0, (self.phase_elapsed_sec / 2.35) * 6.0)
        elif self.phase == "completed":
            overall = 100.0
        else:
            overall = 5.0 + dl_pct * 0.45 + inst_pct * 0.38

        cur_task = self.tasks[self.current_index] if 0 <= self.current_index < total_pkgs else None
        cur_pkg_eta = 0.0
        if self.phase == "downloading" and cur_task and self.current_speed_kib_s > 0:
            cur_pkg_eta = max(0.0, (cur_task.download_kb - cur_task.downloaded_kb) / self.current_speed_kib_s)

        dl_rate = self.current_speed_kib_s if self.current_speed_kib_s > 0 else self.get_effective_download_kib_s()
        inst_rate = self.get_effective_install_kib_s()
        rem_dl_sec = max(0.0, (total_dl_kb - done_dl_kb) / dl_rate) if self.phase in ("partitioning", "downloading") else 0.0
        rem_inst_sec = max(0.0, (total_inst_kb - done_inst_kb) / inst_rate) if self.phase in ("partitioning", "downloading", "installing") else 0.0
        rem_tail = 3.9 if self.phase in ("partitioning", "downloading", "installing") else (
            max(0.0, 3.9 - self.phase_elapsed_sec) if self.phase == "configuring" else (
                max(0.0, 2.35 - self.phase_elapsed_sec) if self.phase == "hooks" else 0.0
            )
        )
        eta_sec = 0.0 if self.phase in ("completed", "cancelled", "failed", "idle") else rem_dl_sec + rem_inst_sec + rem_tail

        completed_pkgs = sum(1 for t in self.tasks if t.status == "installed")
        downloaded_pkgs = sum(1 for t in self.tasks if t.status in ("downloaded", "installing", "installed"))

        return {
            "overallPct": round(min(100.0, overall), 1),
            "downloadPct": round(dl_pct, 1),
            "installPct": round(inst_pct, 1),
            "totalPackages": total_pkgs,
            "downloadedPackages": downloaded_pkgs,
            "completedPackages": completed_pkgs,
            "remainingPackages": max(0, total_pkgs - completed_pkgs),
            "totalDownloadKb": total_dl_kb,
            "downloadedKb": round(done_dl_kb, 1),
            "totalDownloadSize": format_size_kib(total_dl_kb),
            "downloadedSize": format_size_kib(done_dl_kb),
            "totalInstalledKb": total_inst_kb,
            "installedKb": round(done_inst_kb, 1),
            "totalInstalledSize": format_size_kib(total_inst_kb),
            "currentSpeedKibS": round(self.current_speed_kib_s, 1),
            "currentSpeedFormatted": f"{format_size_kib(self.current_speed_kib_s)}/s" if self.current_speed_kib_s > 0 else "0 KiB/s",
            "currentPackage": cur_task.to_dict() if cur_task else None,
            "currentPackageEta": format_duration(cur_pkg_eta),
            "etaSec": round(eta_sec, 1),
            "etaFormatted": format_duration(eta_sec),
            "elapsedSec": round(self.total_elapsed_sec, 1),
            "elapsedFormatted": format_duration(self.total_elapsed_sec),
            "substepLabel": self.substep_label,
        }

    def get_state(self) -> dict[str, Any]:
        plan = self.resolve_plan()
        categories_out: list[dict[str, Any]] = []
        selected_set = set(self.config.get("selectedPackages") or [])
        for cat in PACKAGE_CATEGORIES:
            items: list[dict[str, Any]] = []
            for pname in cat["packages"]:
                spec = self._lookup_spec(pname)
                if not spec:
                    continue
                dl_sec, inst_sec = self._estimate_pkg_durations(spec.download_size, spec.installed_size)
                items.append({
                    "name": spec.name,
                    "version": spec.version,
                    "description": spec.description,
                    "repo": spec.repo,
                    "downloadKb": spec.download_size,
                    "downloadSize": format_size_kib(spec.download_size),
                    "installedKb": spec.installed_size,
                    "installedSize": format_size_kib(spec.installed_size),
                    "estDuration": format_duration(dl_sec + inst_sec),
                    "depends": list(spec.depends),
                    "conflicts": list(spec.conflicts),
                    "selected": spec.name in selected_set,
                    "installed": self.kernel.pkg_db.is_installed(spec.name),
                })
            categories_out.append({
                "id": cat["id"],
                "name": cat["name"],
                "selectedCount": sum(1 for it in items if it["selected"]),
                "packages": items,
            })

        safe_cfg = dict(self.config)
        safe_cfg["userPasswordSet"] = bool(self.config.get("userPassword"))
        safe_cfg["rootPasswordSet"] = bool(self.config.get("rootPassword"))
        safe_cfg["userPassword"] = "*" * len(str(self.config.get("userPassword", ""))) if self.config.get("userPassword") else ""
        safe_cfg["rootPassword"] = "*" * len(str(self.config.get("rootPassword", ""))) if self.config.get("rootPassword") else ""

        return {
            "phase": self.phase,
            "running": self.is_running(),
            "config": safe_cfg,
            "partitions": self.build_partition_layout(),
            "effectiveDownloadSpeed": f"{format_size_kib(self.get_effective_download_kib_s())}/s",
            "effectiveInstallSpeed": f"{format_size_kib(self.get_effective_install_kib_s())}/s",
            "plan": {
                "packageCount": plan["packageCount"],
                "explicitCount": plan["explicitCount"],
                "dependencyCount": plan["dependencyCount"],
                "additionalDependencies": plan["additionalDependencies"],
                "conflicts": plan["conflicts"],
                "missing": plan["missing"],
                "totalDownloadKb": plan["totalDownloadKb"],
                "totalDownloadSize": plan["totalDownloadSize"],
                "totalInstalledKb": plan["totalInstalledKb"],
                "totalInstalledSize": plan["totalInstalledSize"],
                "estDownloadSec": plan["estDownloadSec"],
                "estInstallSec": plan["estInstallSec"],
                "estTotalSec": plan["estTotalSec"],
                "estTotalFormatted": plan["estTotalFormatted"],
                "packages": [t.to_dict() for t in plan["tasks"]],
            },
            "progress": self._compute_progress(),
            "tasks": [t.to_dict() for t in self.tasks],
            "logs": self.logs[-160:],
            "errorMessage": self.error_message,
            "failedPackage": self.failed_package,
            "generatedFiles": self.generated_files[:40],
            "installedDbCount": self.installed_db_count,
            "rebootedProfile": self.rebooted_profile,
            "options": {
                "timezones": list(TIMEZONES),
                "locales": list(LOCALES),
                "keymaps": list(KEYMAPS),
                "architectures": list(ARCHITECTURES),
                "bootloaders": [
                    {"id": b["id"], "name": b["name"], "modes": list(b["modes"]), "desc": b["desc"]}
                    for b in BOOTLOADERS
                ],
                "kernels": list(KERNELS),
                "filesystems": list(FILESYSTEMS),
                "swapModes": list(SWAP_MODES),
                "desktops": [
                    {"id": d["id"], "name": d["name"], "desc": d["desc"], "dm": d["dm"]}
                    for d in DESKTOP_ENVIRONMENTS
                ],
                "downloadSpeedPresets": list(DOWNLOAD_SPEED_PRESETS.values()),
                "customSpeedSamples": [{"label": lbl, "kib_s": val} for lbl, val in CUSTOM_SPEED_SAMPLES_KIB],
                "installSpeedPresets": list(INSTALL_SPEED_PRESETS.values()),
                "categories": categories_out,
            },
        }


def run_archinstall_tui(ctrl: ArchInstallerController) -> int:
    """Native Python ANSI TUI loop for ``archinstall`` when running without Web GUI bridge."""
    import sys
    from archos.core.ansi import ANSI, get_terminal_size, is_interactive_tty, raw_terminal_mode, read_key

    if not is_interactive_tty():
        plan = ctrl.resolve_plan()
        sys.stdout.write(
            f"ArchOS Guided Installer (archinstall 3.0.2-archos)\n"
            f"Profile: {ctrl.config['desktop']} | Host: {ctrl.config['hostname']} | "
            f"FS: {ctrl.config['filesystem']} | Boot: {ctrl.config['bootMode']}/{ctrl.config['bootloader']}\n"
            f"Resolved packages: {plan['packageCount']} ({plan['totalDownloadSize']} download, "
            f"{plan['totalInstalledSize']} installed, est. {plan['estTotalFormatted']})\n"
            f"Run inside an interactive TTY or XFCE desktop for the guided TUI.\n"
        )
        return 0

    menu_fields = [
        ("Hostname", "hostname"),
        ("Username", "username"),
        ("Timezone", "timezone"),
        ("Locale", "locale"),
        ("Keymap", "keymap"),
        ("Boot Mode", "bootMode"),
        ("Bootloader", "bootloader"),
        ("Filesystem", "filesystem"),
        ("Swap Mode", "swapMode"),
        ("Desktop Environment", "desktop"),
        ("Download Speed", "downloadSpeedPreset"),
        ("Install Speed", "installSpeedPreset"),
        ("Install ArchOS (Begin)", "__install__"),
        ("Abort / Exit", "__exit__"),
    ]
    idx = 0
    with raw_terminal_mode():
        sys.stdout.write(ANSI.ALT_SCREEN_ON + ANSI.HIDE_CURSOR)
        sys.stdout.flush()
        try:
            last_t = time.monotonic()
            while True:
                now = time.monotonic()
                dt = now - last_t
                last_t = now
                if ctrl.is_running():
                    ctrl.tick(dt)
                cols, rows = get_terminal_size()
                st = ctrl.get_state()
                out = [ANSI.CLEAR_SCREEN]
                hdr = " ArchOS Guided System Installer (archinstall) — Ephemeral VFS "
                out.append(f"{ANSI.BG_BLUE}{ANSI.BRIGHT_WHITE}{ANSI.BOLD}{hdr[:cols].ljust(cols)}{ANSI.RESET}\n\n")
                if ctrl.phase == "idle":
                    for i, (lbl, key) in enumerate(menu_fields):
                        sel = f"{ANSI.BG_CYAN}{ANSI.BLACK} > " if i == idx else "   "
                        end = ANSI.RESET if i == idx else ""
                        val = "" if key.startswith("__") else f": {ctrl.config.get(key)}"
                        out.append(f"  {sel}{lbl:<22}{val:<32}{end}\n")
                    p = st["plan"]
                    out.append(f"\n  {ANSI.BRIGHT_CYAN}Summary:{ANSI.RESET} {p['packageCount']} pkgs | DL {p['totalDownloadSize']} | Inst {p['totalInstalledSize']} | Est {p['estTotalFormatted']}\n")
                else:
                    prog = st["progress"]
                    bar_w = max(16, min(48, cols - 24))
                    fill = int(bar_w * prog["overallPct"] / 100.0)
                    out.append(f"  Phase: {ANSI.BRIGHT_CYAN}{ctrl.phase.upper()}{ANSI.RESET}  |  Overall: [{'#' * fill}{'-' * (bar_w - fill)}] {prog['overallPct']:.1f}%\n")
                    out.append(f"  Download: {prog['downloadedSize']} / {prog['totalDownloadSize']} ({prog['currentSpeedFormatted']})  |  ETA: {prog['etaFormatted']}\n")
                    out.append(f"  Packages: {prog['completedPackages']}/{prog['totalPackages']} installed  |  {prog['substepLabel']}\n\n")
                    for ln in st["logs"][-max(4, rows - 10):]:
                        out.append(f"  {ln[:cols - 4]}\n")
                out.append(ANSI.move_to(rows, 1))
                foot = " [Up/Down] Navigate  [Enter] Cycle/Start  [r] Retry  [c] Cancel  [q] Quit "
                out.append(f"{ANSI.BG_GRAY}{ANSI.BRIGHT_WHITE}{foot[:cols].ljust(cols)}{ANSI.RESET}")
                sys.stdout.write("".join(out))
                sys.stdout.flush()

                key = read_key(timeout=0.15)
                if not key:
                    continue
                if key in ("q", "CTRL_D") and not ctrl.is_running():
                    break
                if key in ("c", "CTRL_C") and ctrl.is_running():
                    ctrl.cancel_install()
                elif key == "r" and ctrl.phase == "failed":
                    ctrl.retry_failed()
                elif ctrl.phase == "idle":
                    if key == "UP":
                        idx = (idx - 1) % len(menu_fields)
                    elif key == "DOWN":
                        idx = (idx + 1) % len(menu_fields)
                    elif key == "ENTER":
                        _, fk = menu_fields[idx]
                        if fk == "__exit__":
                            break
                        if fk == "__install__":
                            ctrl.start_install()
                        elif fk == "desktop":
                            ids = [d["id"] for d in DESKTOP_ENVIRONMENTS]
                            ctrl.update_config({"desktop": ids[(ids.index(ctrl.config["desktop"]) + 1) % len(ids)]})
                        elif fk == "filesystem":
                            ids = [f["id"] for f in FILESYSTEMS]
                            ctrl.update_config({"filesystem": ids[(ids.index(ctrl.config["filesystem"]) + 1) % len(ids)]})
                        elif fk == "bootMode":
                            ctrl.update_config({"bootMode": "bios" if ctrl.config["bootMode"] == "uefi" else "uefi"})
                        elif fk == "bootloader":
                            ids = [b["id"] for b in BOOTLOADERS]
                            ctrl.update_config({"bootloader": ids[(ids.index(ctrl.config["bootloader"]) + 1) % len(ids)]})
                        elif fk == "swapMode":
                            ids = [s["id"] for s in SWAP_MODES]
                            ctrl.update_config({"swapMode": ids[(ids.index(ctrl.config["swapMode"]) + 1) % len(ids)]})
                        elif fk == "downloadSpeedPreset":
                            ids = ["slow", "average", "fast"]
                            cur = ctrl.config["downloadSpeedPreset"]
                            ctrl.update_config({"downloadSpeedPreset": ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else "average"})
                        elif fk == "installSpeedPreset":
                            ids = ["slow", "average", "fast"]
                            cur = ctrl.config["installSpeedPreset"]
                            ctrl.update_config({"installSpeedPreset": ids[(ids.index(cur) + 1) % len(ids)] if cur in ids else "average"})
                        elif fk == "timezone":
                            ctrl.update_config({"timezone": TIMEZONES[(TIMEZONES.index(ctrl.config["timezone"]) + 1) % len(TIMEZONES)]})
                        elif fk == "locale":
                            ctrl.update_config({"locale": LOCALES[(LOCALES.index(ctrl.config["locale"]) + 1) % len(LOCALES)]})
                        elif fk == "keymap":
                            ctrl.update_config({"keymap": KEYMAPS[(KEYMAPS.index(ctrl.config["keymap"]) + 1) % len(KEYMAPS)]})
        finally:
            sys.stdout.write(ANSI.SHOW_CURSOR + ANSI.ALT_SCREEN_OFF)
            sys.stdout.flush()
    return 0
