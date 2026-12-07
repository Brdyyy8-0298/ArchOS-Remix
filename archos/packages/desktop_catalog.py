"""XFCE4, Xorg, themes, desktop entries, and Shelly packages for the ArchOS catalog."""

from __future__ import annotations

from dataclasses import replace

from archos.packages.metadata import PackageSpec

WALLPAPER_XFCE_STRIPES = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900">
  <defs>
    <linearGradient id="bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#17385c"/>
      <stop offset="50%" stop-color="#296294"/>
      <stop offset="100%" stop-color="#102944"/>
    </linearGradient>
    <linearGradient id="beam" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#5ca7e6" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#1b4975" stop-opacity="0.04"/>
    </linearGradient>
  </defs>
  <rect width="1600" height="900" fill="url(#bg)"/>
  <polygon points="0,900 540,0 840,0 320,900" fill="url(#beam)"/>
  <polygon points="480,900 1080,0 1320,0 740,900" fill="url(#beam)"/>
  <path d="M0,740 Q420,620 820,730 T1600,680 L1600,900 L0,900 Z" fill="#0d2238" opacity="0.55"/>
</svg>
"""

WALLPAPER_XFCE_TEAL = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900">
  <defs>
    <linearGradient id="teal" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0f3f4c"/>
      <stop offset="55%" stop-color="#1b6b7a"/>
      <stop offset="100%" stop-color="#0a2933"/>
    </linearGradient>
  </defs>
  <rect width="1600" height="900" fill="url(#teal)"/>
  <circle cx="1220" cy="240" r="260" fill="#46b8cc" opacity="0.12"/>
  <path d="M0,700 C360,590 680,810 1120,660 C1340,590 1490,640 1600,670 L1600,900 L0,900 Z" fill="#09222b" opacity="0.65"/>
</svg>
"""

WALLPAPER_XFCE_DUSK = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900">
  <defs>
    <linearGradient id="dusk" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#192136"/>
      <stop offset="60%" stop-color="#2c3e5e"/>
      <stop offset="100%" stop-color="#141b29"/>
    </linearGradient>
  </defs>
  <rect width="1600" height="900" fill="url(#dusk)"/>
  <polygon points="0,900 0,680 340,520 670,690 1060,480 1420,660 1600,590 1600,900" fill="#101826" opacity="0.78"/>
</svg>
"""

WALLPAPER_ARCH_DARK = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 900">
  <defs>
    <linearGradient id="arch" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0d131c"/>
      <stop offset="50%" stop-color="#14202e"/>
      <stop offset="100%" stop-color="#0b1017"/>
    </linearGradient>
  </defs>
  <rect width="1600" height="900" fill="url(#arch)"/>
  <path d="M800,250 L940,580 C885,550 835,540 800,540 C765,540 715,550 660,580 Z" fill="#1793d1" opacity="0.18"/>
</svg>
"""


def _desktop(
    name: str,
    generic: str,
    comment: str,
    exec_cmd: str,
    icon: str,
    categories: str,
    terminal: bool = False,
) -> str:
    return (
        "[Desktop Entry]\n"
        "Version=1.0\n"
        "Type=Application\n"
        f"Name={name}\n"
        f"GenericName={generic}\n"
        f"Comment={comment}\n"
        f"Exec={exec_cmd}\n"
        f"Icon={icon}\n"
        f"Categories={categories}\n"
        f"Terminal={'true' if terminal else 'false'}\n"
    )


def _p(
    name: str,
    version: str,
    desc: str,
    repo: str = "extra",
    depends: tuple[str, ...] = (),
    optdepends: tuple[str, ...] = (),
    groups: tuple[str, ...] = (),
    inst_kb: int = 1024,
    dl_kb: int = 256,
    lic: str = "GPL-2.0-or-later",
    cat: str = "desktop",
    cmds: tuple[str, ...] = (),
    files: dict[str, str] | None = None,
    url: str = "https://xfce.org/",
) -> PackageSpec:
    return PackageSpec(
        name=name,
        version=version,
        description=desc,
        repo=repo,
        depends=depends,
        optdepends=optdepends,
        groups=groups,
        installed_size=inst_kb,
        download_size=dl_kb,
        license=lic,
        category=cat,
        commands=cmds,
        files=files or {},
        url=url,
    )


def build_desktop_packages() -> list[PackageSpec]:
    """Return Xorg, XFCE4, XFCE4-Goodies, theme, and Shelly package definitions."""
    return [
        # Xorg Xinit
        _p(
            "xorg-xinit",
            "1.4.2-2",
            "X.Org initialisation program (startx / xinit)",
            depends=("xorg-server", "bash"),
            inst_kb=140,
            dl_kb=42,
            lic="MIT",
            cat="desktop",
            cmds=("startx", "startx.sh", "xinit"),
            files={
                "/etc/X11/xinit/xinitrc": (
                    "#!/bin/sh\n"
                    "# /etc/X11/xinit/xinitrc - Default Xorg initialization script\n"
                    "if [ -f \"$HOME/.xinitrc\" ]; then\n"
                    "  . \"$HOME/.xinitrc\"\n"
                    "else\n"
                    "  exec startxfce4\n"
                    "fi\n"
                ),
            },
            url="https://xorg.freedesktop.org/",
        ),

        # XFCE Core Libraries
        _p(
            "libxfce4util",
            "4.20.0-1",
            "Basic utility non-GUI functions for Xfce",
            depends=("glib2",),
            inst_kb=960,
            dl_kb=185,
            lic="LGPL-2.0-or-later",
            groups=("xfce4",),
        ),
        _p(
            "xfconf",
            "4.20.0-1",
            "D-Bus-based configuration storage system for Xfce",
            depends=("dbus", "glib2", "libxfce4util"),
            inst_kb=1140,
            dl_kb=245,
            groups=("xfce4",),
            cmds=("xfconf-query", "xfsettingsd", "gtk-update-icon-cache", "xfce-papirus-switch", "xinput", "evtest", "xfce-fix-touchscreen"),
        ),
        _p(
            "libxfce4ui",
            "4.20.0-1",
            "Widgets library for the Xfce desktop environment",
            depends=("gtk3", "xfconf", "libxfce4util"),
            inst_kb=2420,
            dl_kb=460,
            lic="LGPL-2.0-or-later",
            groups=("xfce4",),
        ),
        _p(
            "exo",
            "4.20.0-1",
            "Application library for Xfce",
            depends=("libxfce4ui", "gtk3"),
            inst_kb=2140,
            dl_kb=420,
            groups=("xfce4",),
            cmds=("exo-open",),
        ),
        _p(
            "garcon",
            "4.20.0-1",
            "Freedesktop.org compliant menu implementation for Xfce",
            depends=("glib2", "libxfce4ui"),
            inst_kb=1180,
            dl_kb=240,
            lic="LGPL-2.0-or-later",
            groups=("xfce4",),
        ),
        _p(
            "tumbler",
            "4.20.0-1",
            "D-Bus service for applications to request thumbnails",
            depends=("glib2", "libpng", "libjpeg-turbo"),
            inst_kb=1280,
            dl_kb=295,
            groups=("xfce4",),
        ),

        # XFWM4 + Themes
        _p(
            "xfwm4",
            "4.20.0-1",
            "Xfce's window manager",
            depends=("libxfce4ui", "xfconf", "xorg-server"),
            inst_kb=4280,
            dl_kb=840,
            groups=("xfce4",),
            cmds=("xfwm4", "xfwm4-settings", "xfwm4-tweaks-settings"),
            files={
                "/usr/share/applications/xfce-wm-settings.desktop": _desktop(
                    "Window Manager",
                    "Window Manager",
                    "Configure window behavior and shortcuts",
                    "xfwm4-settings",
                    "xfwm4",
                    "Settings;DesktopSettings;",
                ),
            },
        ),
        _p(
            "xfwm4-themes",
            "4.10.0-5",
            "A set of additionnal themes for the Xfce window manager",
            depends=("xfwm4",),
            inst_kb=3120,
            dl_kb=580,
            groups=("xfce4",),
        ),

        # XFCE4 Panel
        _p(
            "xfce4-panel",
            "4.20.0-1",
            "Panel for the Xfce desktop environment",
            depends=("exo", "garcon", "libxfce4ui", "xfconf"),
            inst_kb=6420,
            dl_kb=1280,
            groups=("xfce4",),
            cmds=("xfce4-panel",),
            files={
                "/usr/share/applications/xfce4-panel-preferences.desktop": _desktop(
                    "Panel",
                    "Panel Preferences",
                    "Customize the Xfce panel",
                    "xfce4-panel --preferences",
                    "xfce4-panel",
                    "Settings;DesktopSettings;",
                ),
            },
        ),

        # XFDesktop + Wallpapers
        _p(
            "xfdesktop",
            "4.20.0-1",
            "Xfce's desktop manager",
            depends=("garcon", "libxfce4ui", "xfconf", "thunar"),
            inst_kb=5280,
            dl_kb=1420,
            groups=("xfce4",),
            cmds=("xfdesktop", "xfdesktop-settings"),
            files={
                "/usr/share/backgrounds/xfce/xfce-stripes.svg": WALLPAPER_XFCE_STRIPES,
                "/usr/share/backgrounds/xfce/xfce-teal.svg": WALLPAPER_XFCE_TEAL,
                "/usr/share/backgrounds/xfce/xfce-dusk.svg": WALLPAPER_XFCE_DUSK,
                "/usr/share/backgrounds/xfce/arch-dark.svg": WALLPAPER_ARCH_DARK,
                "/usr/share/applications/xfce-backdrop-settings.desktop": _desktop(
                    "Desktop",
                    "Desktop Settings",
                    "Set desktop background and menu and icon behavior",
                    "xfdesktop-settings",
                    "preferences-desktop-wallpaper",
                    "Settings;DesktopSettings;",
                ),
            },
        ),

        # XFCE4 Session
        _p(
            "xfce4-session",
            "4.20.0-1",
            "Xfce's session manager",
            depends=("libxfce4ui", "xfconf", "xorg-server", "polkit"),
            inst_kb=2840,
            dl_kb=540,
            groups=("xfce4",),
            cmds=("startxfce4", "xfce4-session", "xfce4-session-logout", "xfce4-session-settings"),
            files={
                "/usr/share/applications/xfce-session-settings.desktop": _desktop(
                    "Session and Startup",
                    "Session and Startup",
                    "Customize desktop startup and splash screen",
                    "xfce4-session-settings",
                    "xfce4-session",
                    "Settings;System;",
                ),
            },
        ),

        # XFCE4 Settings
        _p(
            "xfce4-settings",
            "4.20.0-1",
            "Xfce's Configuration System",
            depends=("exo", "garcon", "libxfce4ui", "xfconf"),
            inst_kb=5420,
            dl_kb=1040,
            groups=("xfce4",),
            cmds=(
                "xfce4-settings-manager",
                "xfce4-appearance-settings",
                "xfce4-keyboard-settings",
                "xfce4-mouse-settings",
            ),
            files={
                "/usr/share/applications/xfce-settings-manager.desktop": _desktop(
                    "Settings Manager",
                    "Settings Manager",
                    "Graphical Settings Manager for Xfce 4",
                    "xfce4-settings-manager",
                    "preferences-desktop",
                    "Settings;XFCE;",
                ),
                "/usr/share/applications/xfce-ui-settings.desktop": _desktop(
                    "Appearance",
                    "Appearance",
                    "Customize the look of your desktop",
                    "xfce4-appearance-settings",
                    "preferences-desktop-theme",
                    "Settings;DesktopSettings;",
                ),
                "/usr/share/applications/xfce-keyboard-settings.desktop": _desktop(
                    "Keyboard",
                    "Keyboard Settings",
                    "Edit keyboard settings and application shortcuts",
                    "xfce4-keyboard-settings",
                    "preferences-desktop-keyboard",
                    "Settings;HardwareSettings;",
                ),
            },
        ),

        # XFCE4 Appfinder
        _p(
            "xfce4-appfinder",
            "4.20.0-1",
            "Application finder for Xfce",
            depends=("garcon", "libxfce4ui", "xfconf"),
            inst_kb=1240,
            dl_kb=285,
            groups=("xfce4",),
            cmds=("xfce4-appfinder", "xfrun4"),
            files={
                "/usr/share/applications/xfce4-appfinder.desktop": _desktop(
                    "Application Finder",
                    "Application Finder",
                    "Find and launch applications installed on your system",
                    "xfce4-appfinder",
                    "system-search",
                    "Utility;Core;",
                ),
            },
        ),

        # XFCE4 Power Manager
        _p(
            "xfce4-power-manager",
            "4.20.0-1",
            "Power manager for the Xfce desktop",
            depends=("libxfce4ui", "xfconf", "dbus"),
            inst_kb=3120,
            dl_kb=680,
            groups=("xfce4",),
            cmds=("xfce4-power-manager", "xfce4-power-manager-settings"),
            files={
                "/usr/share/applications/xfce4-power-manager-settings.desktop": _desktop(
                    "Power Manager",
                    "Power Manager",
                    "Settings for the Xfce Power Manager",
                    "xfce4-power-manager-settings",
                    "xfce4-power-manager-settings",
                    "Settings;HardwareSettings;",
                ),
            },
        ),

        # XFCE4 Terminal
        _p(
            "xfce4-terminal",
            "1.1.4-1",
            "A modern terminal emulator primarily for the Xfce desktop environment",
            depends=("libxfce4ui", "gtk3", "xfconf"),
            inst_kb=4120,
            dl_kb=880,
            groups=("xfce4",),
            cmds=("xfce4-terminal",),
            files={
                "/usr/share/applications/xfce4-terminal.desktop": _desktop(
                    "Xfce Terminal",
                    "Terminal Emulator",
                    "Terminal Emulator for Xfce",
                    "xfce4-terminal",
                    "utilities-terminal",
                    "System;TerminalEmulator;",
                ),
            },
        ),

        # Thunar File Manager
        _p(
            "thunar",
            "4.20.0-1",
            "Modern, fast and easy-to-use file manager for Xfce",
            depends=("exo", "libxfce4ui", "xfconf", "tumbler"),
            inst_kb=7840,
            dl_kb=1640,
            groups=("xfce4",),
            cmds=("thunar",),
            files={
                "/usr/share/applications/thunar.desktop": _desktop(
                    "Thunar File Manager",
                    "File Manager",
                    "Browse the filesystem with the file manager",
                    "thunar",
                    "system-file-manager",
                    "System;FileManager;Core;",
                ),
            },
        ),
        _p(
            "thunar-volman",
            "4.20.0-1",
            "Automatic management of removable drives and media for Thunar",
            depends=("thunar", "exo", "libxfce4ui"),
            inst_kb=940,
            dl_kb=195,
            groups=("xfce4",),
        ),

        # Themes & Icons
        _p(
            "greybird-gtk-theme",
            "3.23.4-1",
            "Desktop Suite for Xfce (Default Greybird theme)",
            depends=("gtk3",),
            inst_kb=2840,
            dl_kb=620,
            cat="desktop",
        ),
        _p(
            "elementary-xfce-icons",
            "0.20-1",
            "Elementary icon theme configured for Xfce",
            depends=("gtk3",),
            inst_kb=24200,
            dl_kb=5840,
            cat="desktop",
        ),
        _p(
            "arc-gtk-theme",
            "20221218-2",
            "A flat theme with transparent elements for GTK 3, GTK 2 and GNOME Shell",
            depends=("gtk3",),
            inst_kb=4120,
            dl_kb=780,
            cat="desktop",
        ),
        _p(
            "papirus-icon-theme",
            "20240501-1",
            "Papirus icon theme (Papirus, Papirus-Dark, Papirus-Light)",
            depends=("gtk3",),
            inst_kb=88400,
            dl_kb=21400,
            lic="GPL-3.0-only",
            cat="desktop",
            url="https://github.com/PapirusDevelopmentTeam/papirus-icon-theme",
            files={
                "/usr/share/icons/hicolor/index.theme": (
                    "[Icon Theme]\nName=Hicolor\nComment=Fallback icon theme\n"
                    "Hidden=true\nDirectories=16x16/apps,24x24/apps,48x48/apps\n"
                ),
                "/usr/share/icons/Papirus/index.theme": (
                    "[Icon Theme]\nName=Papirus\nComment=Papirus icon theme for Linux\n"
                    "Inherits=breeze,hicolor\nExample=folder\n"
                    "Directories=16x16/places,24x24/panel,48x48/apps,48x48/places\n"
                ),
                "/usr/share/icons/Papirus/48x48/places/.folder-color": "blue\n",
                "/usr/share/icons/Papirus-Dark/index.theme": (
                    "[Icon Theme]\nName=Papirus-Dark\nComment=Papirus-Dark icon theme for Linux\n"
                    "Inherits=Papirus,breeze-dark,hicolor\nExample=folder\n"
                    "Directories=16x16/places,24x24/panel,48x48/apps,48x48/places\n"
                ),
                "/usr/share/icons/Papirus-Dark/48x48/places/.folder-color": "blue\n",
                "/usr/share/icons/Papirus-Light/index.theme": (
                    "[Icon Theme]\nName=Papirus-Light\nComment=Papirus-Light icon theme for Linux\n"
                    "Inherits=Papirus,breeze,hicolor\nExample=folder\n"
                    "Directories=16x16/places,24x24/panel,48x48/apps,48x48/places\n"
                ),
                "/usr/share/icons/Papirus-Light/48x48/places/.folder-color": "blue\n",
            },
        ),
        _p(
            "papirus-folders",
            "1.13.1-1",
            "Script that allows changing the color of folders in Papirus icon theme",
            depends=("papirus-icon-theme", "bash"),
            cmds=("papirus-folders",),
            inst_kb=128,
            dl_kb=32,
            lic="MIT",
            cat="desktop",
            url="https://github.com/PapirusDevelopmentTeam/papirus-folders",
        ),

        # XFCE4 Metapackage / Group
        _p(
            "xfce4",
            "4.20-1",
            "Xfce Desktop Environment (Core Suite)",
            depends=(
                "xfwm4",
                "xfwm4-themes",
                "xfce4-panel",
                "xfdesktop",
                "xfce4-session",
                "xfce4-settings",
                "xfce4-appfinder",
                "xfce4-power-manager",
                "xfce4-terminal",
                "thunar",
                "thunar-volman",
                "greybird-gtk-theme",
                "elementary-xfce-icons",
            ),
            optdepends=("xfce4-goodies: extra Xfce applications and panel plugins",),
            groups=("xfce4",),
            inst_kb=32,
            dl_kb=8,
        ),

        # XFCE4 Goodies Applications & Plugins
        _p(
            "mousepad",
            "0.6.3-1",
            "Simple text editor for Xfce",
            depends=("gtk3", "xfconf"),
            inst_kb=2480,
            dl_kb=540,
            groups=("xfce4-goodies",),
            cat="office",
            cmds=("mousepad",),
            files={
                "/usr/share/applications/mousepad.desktop": _desktop(
                    "Mousepad",
                    "Text Editor",
                    "Simple Text Editor",
                    "mousepad",
                    "accessories-text-editor",
                    "Utility;TextEditor;",
                ),
            },
        ),
        _p(
            "ristretto",
            "0.13.2-1",
            "A fast and lightweight picture-viewer for Xfce",
            depends=("libxfce4ui", "xfconf", "tumbler", "libpng", "libjpeg-turbo"),
            inst_kb=1640,
            dl_kb=380,
            groups=("xfce4-goodies",),
            cat="graphics",
            cmds=("ristretto",),
            files={
                "/usr/share/applications/ristretto.desktop": _desktop(
                    "Ristretto Image Viewer",
                    "Image Viewer",
                    "Look at your images easily",
                    "ristretto",
                    "image-x-generic",
                    "Graphics;Viewer;",
                ),
            },
        ),
        _p(
            "parole",
            "4.18.2-1",
            "Modern media player based on the GStreamer framework for Xfce",
            depends=("libxfce4ui", "xfconf", "ffmpeg"),
            inst_kb=2840,
            dl_kb=640,
            groups=("xfce4-goodies",),
            cat="multimedia",
            cmds=("parole",),
            files={
                "/usr/share/applications/parole.desktop": _desktop(
                    "Parole Media Player",
                    "Media Player",
                    "Play your own media",
                    "parole",
                    "multimedia-player",
                    "AudioVideo;Player;",
                ),
            },
        ),
        _p(
            "orage",
            "4.18.0-2",
            "A simple calendar application with reminders for Xfce",
            depends=("libxfce4ui", "xfconf"),
            inst_kb=3420,
            dl_kb=890,
            groups=("xfce4-goodies",),
            cat="office",
            cmds=("orage",),
            files={
                "/usr/share/applications/orage.desktop": _desktop(
                    "Orage Calendar",
                    "Calendar",
                    "Desktop calendar and reminder organizer",
                    "orage",
                    "x-office-calendar",
                    "Office;Calendar;",
                ),
            },
        ),
        _p(
            "xfce4-taskmanager",
            "1.5.7-1",
            "Easy to use task manager for Xfce",
            depends=("libxfce4ui", "xfconf"),
            inst_kb=980,
            dl_kb=220,
            groups=("xfce4-goodies",),
            cat="system",
            cmds=("xfce4-taskmanager",),
            files={
                "/usr/share/applications/xfce4-taskmanager.desktop": _desktop(
                    "Task Manager",
                    "Task Manager",
                    "Easy to use task manager",
                    "xfce4-taskmanager",
                    "utilities-system-monitor",
                    "System;Monitor;",
                ),
            },
        ),
        _p(
            "xfce4-screenshooter",
            "1.11.1-1",
            "An application to take screenshots",
            depends=("libxfce4ui", "xfconf", "exo"),
            inst_kb=1140,
            dl_kb=280,
            groups=("xfce4-goodies",),
            cat="accessories",
            cmds=("xfce4-screenshooter",),
            files={
                "/usr/share/applications/xfce4-screenshooter.desktop": _desktop(
                    "Screenshot",
                    "Screenshot",
                    "Take screenshots of the entire screen, active window or region",
                    "xfce4-screenshooter",
                    "applets-screenshooter",
                    "Utility;Accessories;",
                ),
            },
        ),
        _p(
            "xfce4-notifyd",
            "0.9.6-1",
            "Notification daemon for the Xfce desktop",
            depends=("libxfce4ui", "xfconf", "dbus"),
            inst_kb=1320,
            dl_kb=290,
            groups=("xfce4-goodies",),
            cmds=("xfce4-notifyd-config",),
        ),
        _p(
            "xfce4-whiskermenu-plugin",
            "2.8.3-1",
            "Menu for Xfce4",
            depends=("xfce4-panel", "garcon"),
            inst_kb=1480,
            dl_kb=340,
            groups=("xfce4-goodies",),
        ),
        _p(
            "xfce4-pulseaudio-plugin",
            "0.4.9-1",
            "Pulseaudio plugin for Xfce4 panel",
            depends=("xfce4-panel", "pulseaudio"),
            inst_kb=680,
            dl_kb=160,
            groups=("xfce4-goodies",),
        ),
        _p(
            "xfce4-clipman-plugin",
            "1.6.6-1",
            "A clipboard plugin for the Xfce4 panel",
            depends=("xfce4-panel",),
            inst_kb=820,
            dl_kb=195,
            groups=("xfce4-goodies",),
        ),
        _p(
            "xfce4-goodies",
            "4.20-1",
            "Collection of extra applications and plugins for the Xfce desktop",
            depends=(
                "mousepad",
                "ristretto",
                "parole",
                "orage",
                "xfce4-taskmanager",
                "xfce4-screenshooter",
                "xfce4-notifyd",
                "xfce4-whiskermenu-plugin",
                "xfce4-pulseaudio-plugin",
                "xfce4-clipman-plugin",
            ),
            groups=("xfce4-goodies",),
            inst_kb=24,
            dl_kb=6,
        ),

        # Shelly — ArchOS Graphical App Store
        _p(
            "shelly",
            "1.4.2-1",
            "Modern graphical software center and Pacman app store for ArchOS Linux",
            repo="extra",
            depends=("gtk4", "pacman", "dbus", "python"),
            inst_kb=4280,
            dl_kb=980,
            lic="GPL-3.0-or-later",
            cat="system",
            cmds=("shelly",),
            files={
                "/usr/share/applications/shelly.desktop": _desktop(
                    "Shelly Software",
                    "Software Center",
                    "Browse, install, update, and manage ArchOS packages",
                    "shelly",
                    "system-software-install",
                    "System;PackageManager;",
                ),
                "/etc/shelly/shelly.conf": (
                    "# /etc/shelly/shelly.conf\n"
                    "[general]\n"
                    "backend = pacman\n"
                    "check_disk_space = true\n"
                    "confirm_transactions = true\n"
                ),
            },
            url="https://archos.local/shelly",
        ),
        _p(
            "archinstall",
            "3.0.2-1",
            "Guided terminal-based Arch Linux system installer for ArchOS",
            repo="extra",
            depends=("python", "pacman"),
            inst_kb=3120,
            dl_kb=740,
            lic="GPL-3.0-or-later",
            cat="system",
            cmds=("archinstall",),
            files={
                "/usr/share/applications/archinstall.desktop": _desktop(
                    "ArchOS Installer",
                    "System Installer",
                    "Guided terminal-based Arch Linux system installer (archinstall)",
                    "archinstall",
                    "system-software-install",
                    "System;Utility;",
                ),
            },
            url="https://archinstall.archlinux.page/",
        ),
    ]


EXTRA_DESKTOP_FILES: dict[str, dict[str, str]] = {
    "firefox": {
        "/usr/share/applications/firefox.desktop": _desktop(
            "Firefox", "Web Browser", "Browse the World Wide Web", "firefox", "firefox", "Network;WebBrowser;"
        )
    },
    "chromium": {
        "/usr/share/applications/chromium.desktop": _desktop(
            "Chromium", "Web Browser", "Access the Internet", "chromium", "chromium", "Network;WebBrowser;"
        )
    },
    "thunderbird": {
        "/usr/share/applications/thunderbird.desktop": _desktop(
            "Thunderbird", "Mail Client", "Read and write emails", "thunderbird", "thunderbird", "Network;Email;"
        )
    },
    "gimp": {
        "/usr/share/applications/gimp.desktop": _desktop(
            "GIMP", "Image Editor", "Create images and edit photographs", "gimp", "gimp", "Graphics;2DGraphics;"
        )
    },
    "inkscape": {
        "/usr/share/applications/inkscape.desktop": _desktop(
            "Inkscape", "Vector Graphics Editor", "Create and edit Scalable Vector Graphics", "inkscape", "inkscape", "Graphics;VectorGraphics;"
        )
    },
    "krita": {
        "/usr/share/applications/krita.desktop": _desktop(
            "Krita", "Digital Painting", "Digital painting and illustration", "krita", "krita", "Graphics;2DGraphics;"
        )
    },
    "blender": {
        "/usr/share/applications/blender.desktop": _desktop(
            "Blender", "3D Modeler", "3D modeling, animation, rendering", "blender", "blender", "Graphics;3DGraphics;"
        )
    },
    "vlc": {
        "/usr/share/applications/vlc.desktop": _desktop(
            "VLC media player", "Media Player", "Read, capture, broadcast your multimedia streams", "vlc", "vlc", "AudioVideo;Player;"
        )
    },
    "mpv": {
        "/usr/share/applications/mpv.desktop": _desktop(
            "mpv Media Player", "Media Player", "Play movies and songs", "mpv", "mpv", "AudioVideo;Player;"
        )
    },
    "audacity": {
        "/usr/share/applications/audacity.desktop": _desktop(
            "Audacity", "Sound Editor", "Record and edit audio files", "audacity", "audacity", "AudioVideo;Audio;"
        )
    },
    "obs-studio": {
        "/usr/share/applications/obs.desktop": _desktop(
            "OBS Studio", "Streaming & Recording", "Free and open source streaming software", "obs", "obs", "AudioVideo;Recorder;"
        )
    },
    "kdenlive": {
        "/usr/share/applications/kdenlive.desktop": _desktop(
            "Kdenlive", "Video Editor", "Nonlinear video editor", "kdenlive", "kdenlive", "AudioVideo;Video;"
        )
    },
    "libreoffice-fresh": {
        "/usr/share/applications/libreoffice.desktop": _desktop(
            "LibreOffice", "Office Suite", "Office productivity suite", "libreoffice", "libreoffice-startcenter", "Office;"
        )
    },
    "keepassxc": {
        "/usr/share/applications/keepassxc.desktop": _desktop(
            "KeePassXC", "Password Manager", "Store and manage passwords securely", "keepassxc", "keepassxc", "Utility;Security;"
        )
    },
    "htop": {
        "/usr/share/applications/htop.desktop": _desktop(
            "htop", "Process Viewer", "Show System Processes", "htop", "utilities-system-monitor", "System;Monitor;", terminal=True
        )
    },
    "btop": {
        "/usr/share/applications/btop.desktop": _desktop(
            "btop++", "Resource Monitor", "Resource monitor that shows usage and stats", "btop", "utilities-system-monitor", "System;Monitor;", terminal=True
        )
    },
    "neovim": {
        "/usr/share/applications/nvim.desktop": _desktop(
            "Neovim", "Text Editor", "Edit text files", "nvim", "nvim", "Development;TextEditor;", terminal=True
        )
    },
    "vim": {
        "/usr/share/applications/vim.desktop": _desktop(
            "Vim", "Text Editor", "Edit text files", "vim", "vim", "Development;TextEditor;", terminal=True
        )
    },
    "nano": {
        "/usr/share/applications/nano.desktop": _desktop(
            "GNU nano", "Text Editor", "Edit text files in terminal", "nano", "accessories-text-editor", "Utility;TextEditor;", terminal=True
        )
    },
}


def attach_desktop_metadata(catalog: dict[str, PackageSpec]) -> None:
    """Register desktop packages and attach .desktop files to existing GUI apps."""
    for spec in build_desktop_packages():
        catalog[spec.name] = spec

    for pkg_name, extra_files in EXTRA_DESKTOP_FILES.items():
        if pkg_name in catalog:
            existing = catalog[pkg_name]
            merged_files = dict(existing.files)
            merged_files.update(extra_files)
            catalog[pkg_name] = replace(existing, files=merged_files)
