"""Comprehensive unit and subsystem integration tests for ArchOS."""

from __future__ import annotations

import io
import os
import tempfile
import unittest

from archos.core.exceptions import PermissionDeniedError
from archos.core.kernel import ArchOSKernel
from archos.shell.executor import ExecContext


def run_cmd(kernel: ArchOSKernel, cmd: str, stdin_text: str = "") -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    ctx = ExecContext(
        kernel=kernel,
        state=kernel.shell.state,
        executor=kernel.shell.executor,
        stdin=io.StringIO(stdin_text),
        stdout=out,
        stderr=err,
        interactive=False,
        prompt_fn=lambda _p: "y",
        is_tty=False,
    )
    rc = kernel.shell.executor.execute_source(cmd, ctx)
    return rc, out.getvalue(), err.getvalue()


class TestArchOS(unittest.TestCase):
    def setUp(self) -> None:
        self.kernel = ArchOSKernel()

    def test_initial_fhs_structure_and_non_persistence(self) -> None:
        required_dirs = [
            "/bin", "/boot", "/dev", "/etc", "/home/user", "/lib", "/lib64",
            "/media", "/mnt", "/opt", "/proc", "/root", "/run", "/sbin",
            "/srv", "/sys", "/tmp", "/usr/bin", "/usr/include", "/usr/lib",
            "/usr/local", "/usr/share", "/usr/sbin", "/var/cache", "/var/lib/pacman",
            "/var/log", "/var/tmp",
        ]
        for d in required_dirs:
            self.assertTrue(self.kernel.vfs.isdir(d), f"Missing FHS directory: {d}")

        # Host filesystem must not be touched
        marker = "archos_non_persist_test_marker_99123.txt"
        rc, _, _ = run_cmd(self.kernel, f"echo secret > /tmp/{marker}")
        self.assertEqual(rc, 0)
        self.assertTrue(self.kernel.vfs.isfile(f"/tmp/{marker}"))
        self.assertFalse(os.path.exists(f"/tmp/{marker}"))

        # New kernel instance starts completely clean
        fresh = ArchOSKernel()
        self.assertFalse(fresh.vfs.exists(f"/tmp/{marker}"))

    def test_shell_parsing_quotes_pipes_redirections_and_chaining(self) -> None:
        rc, out, _ = run_cmd(self.kernel, "echo 'a   b' \"hello $USER\" > ~/test.txt && cat ~/test.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "a   b hello user")

        rc, out, _ = run_cmd(self.kernel, "echo line2 >> ~/test.txt && wc -l < ~/test.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "2")

        # Pipes + grep + sort + uniq
        rc, out, _ = run_cmd(
            self.kernel,
            "printf 'banana\\napple\\nbanana\\ncherry\\n' | sort | uniq -c | grep banana",
        )
        self.assertEqual(rc, 0)
        self.assertIn("2 banana", out)

        # Command substitution & arithmetic
        rc, out, _ = run_cmd(self.kernel, "X=$((6 * 7)); echo \"ans=$X who=$(whoami)\"")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "ans=42 who=user")

        # Conditional && and ||
        rc, out, _ = run_cmd(self.kernel, "false && echo no || echo fallback")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "fallback")

        # stderr redirection & 2>&1
        rc, out, err = run_cmd(self.kernel, "cat /no/such/file 2> ~/err.txt; cat ~/err.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("No such file or directory", out)

        rc, out, err = run_cmd(self.kernel, "cat /no/such/file 2>&1 | grep -o 'No such file'")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "No such file")
        self.assertEqual(err, "")

    def test_shell_scripting_if_for_while_and_functions(self) -> None:
        script = """
        greet() {
            echo "hi $1"
        }
        for item in one two three; do
            if [ "$item" = "two" ]; then
                greet "$item"
            fi
        done
        i=0
        while [ $i -lt 3 ]; do
            i=$((i + 1))
        done
        echo "count=$i"
        """
        rc, out, err = run_cmd(self.kernel, script)
        self.assertEqual(rc, 0, err)
        self.assertEqual(out.splitlines(), ["hi two", "count=3"])

    def test_wildcards_and_symlinks(self) -> None:
        run_cmd(self.kernel, "mkdir -p ~/wtest && touch ~/wtest/a.py ~/wtest/b.py ~/wtest/c.txt")
        rc, out, _ = run_cmd(self.kernel, "echo ~/wtest/*.py")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "/home/user/wtest/a.py /home/user/wtest/b.py")

        rc, out, _ = run_cmd(self.kernel, "ln -s /home/user/wtest/a.py ~/wtest/link.py && readlink ~/wtest/link.py")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "/home/user/wtest/a.py")

    def test_permissions_and_ownership(self) -> None:
        run_cmd(self.kernel, "echo secret > ~/priv.txt && chmod 600 ~/priv.txt")
        # Regular user cannot read /etc/shadow or /root
        rc, _, err = run_cmd(self.kernel, "cat /etc/shadow")
        self.assertNotEqual(rc, 0)
        self.assertIn("Permission denied", err)

        # Remove read permission from own file
        run_cmd(self.kernel, "chmod 000 ~/priv.txt")
        rc, _, err = run_cmd(self.kernel, "cat ~/priv.txt")
        self.assertNotEqual(rc, 0)
        self.assertIn("Permission denied", err)

        # Root via sudo can read it
        rc, out, _ = run_cmd(self.kernel, "sudo cat ~/priv.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "secret")

        # Restore permission using symbolic chmod
        run_cmd(self.kernel, "chmod u+rw ~/priv.txt")
        rc, out, _ = run_cmd(self.kernel, "cat ~/priv.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "secret")

    def test_user_management_and_switching(self) -> None:
        rc, _, err = run_cmd(self.kernel, "sudo useradd -m -G wheel alice")
        self.assertEqual(rc, 0, err)
        self.assertTrue(self.kernel.vfs.isdir("/home/alice"))
        passwd_txt = self.kernel.vfs.read_file("/etc/passwd", bypass_perm=True)
        self.assertIn("alice:x:", passwd_txt)

        rc, out, _ = run_cmd(self.kernel, "groups alice")
        self.assertEqual(rc, 0)
        self.assertIn("wheel", out)

        # Switch to root via sudo -u or su (root can su without password)
        rc, out, _ = run_cmd(self.kernel, "sudo su -c 'whoami' alice")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "alice")

        # Chown to alice
        run_cmd(self.kernel, "touch ~/owned.txt && sudo chown alice:alice ~/owned.txt")
        node = self.kernel.vfs.stat("/home/user/owned.txt", bypass_perm=True)
        self.assertEqual(node.uid, self.kernel.users.get_user("alice").uid)

        # Delete user
        rc, _, _ = run_cmd(self.kernel, "sudo userdel -r alice")
        self.assertEqual(rc, 0)
        self.assertFalse(self.kernel.vfs.exists("/home/alice"))

    def test_pacman_catalog_search_deps_conflicts_and_upgrades(self) -> None:
        # Catalog has 200+ packages
        self.assertGreaterEqual(len(self.kernel.pacman.repo_mgr.packages), 200)

        # Non-root cannot install
        rc, _, err = run_cmd(self.kernel, "pacman -S --noconfirm tree")
        self.assertNotEqual(rc, 0)
        self.assertIn("root", err)

        # Search repositories
        rc, out, _ = run_cmd(self.kernel, "pacman -Ss neovim")
        self.assertEqual(rc, 0)
        self.assertIn("extra/neovim", out)

        # Dependency resolution: installing neovim installs luajit, libuv, msgpack-c, tree-sitter
        rc, out, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm neovim")
        self.assertEqual(rc, 0, err)
        self.assertTrue(self.kernel.pacman.db.is_installed("neovim"))
        self.assertTrue(self.kernel.pacman.db.is_installed("luajit"))
        self.assertTrue(self.kernel.vfs.isfile("/usr/bin/nvim"))

        # Reverse dependency protection: cannot remove luajit while neovim depends on it
        rc, _, err = run_cmd(self.kernel, "sudo pacman -R --noconfirm luajit")
        self.assertNotEqual(rc, 0)
        self.assertIn("breaks dependency", err)

        # Conflict detection: iptables is installed; installing iptables-nft must fail
        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm iptables-nft")
        self.assertNotEqual(rc, 0)
        self.assertIn("conflict", err)

        # Upgrade detection and -Syu
        rc, out, _ = run_cmd(self.kernel, "pacman -Qu")
        self.assertEqual(rc, 0)
        self.assertIn("curl", out)

        rc, out, _ = run_cmd(self.kernel, "sudo pacman -Syu --noconfirm")
        self.assertEqual(rc, 0)
        self.assertIn("(upgrading) curl", out)

        # No more upgrades
        rc, _, _ = run_cmd(self.kernel, "pacman -Qu")
        self.assertNotEqual(rc, 0)

        # -F file database query & -Qo local owner
        rc, out, _ = run_cmd(self.kernel, "pacman -Qo /usr/bin/nvim")
        self.assertEqual(rc, 0)
        self.assertIn("owned by neovim", out)

        rc, out, _ = run_cmd(self.kernel, "pacman -F cowsay")
        self.assertEqual(rc, 0)
        self.assertIn("extra/cowsay", out)

    def test_transaction_rollback_on_failure(self) -> None:
        # Inject an error during _install_single to verify atomic rollback
        orig = self.kernel.tx_engine._install_single

        def failing_install(spec, reason):
            if spec.name == "cowsay":
                raise RuntimeError("simulated disk write failure")
            return orig(spec, reason)

        self.kernel.tx_engine._install_single = failing_install
        try:
            rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm cowsay")
            self.assertNotEqual(rc, 0)
            self.assertIn("rolled back", err)
            # Dependency `perl` (if newly added) or `cowsay` must not remain half-installed
            self.assertFalse(self.kernel.pacman.db.is_installed("cowsay"))
            self.assertFalse(self.kernel.vfs.exists("/usr/bin/cowsay"))
        finally:
            self.kernel.tx_engine._install_single = orig

    def test_end_to_end_neovim_lifecycle_and_restart_clean_state(self) -> None:
        # 1. Verify nvim unavailable initially
        rc, _, err = run_cmd(self.kernel, "nvim --version")
        self.assertEqual(rc, 127)
        self.assertIn("command not found", err)
        self.assertIn("sudo pacman -S neovim", err)

        # 2. Install neovim
        rc, _, _ = run_cmd(self.kernel, "sudo pacman -S --noconfirm neovim")
        self.assertEqual(rc, 0)
        rc, out, _ = run_cmd(self.kernel, "which nvim")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "/usr/bin/nvim")

        # 3. Edit/create file via nvim non-tty fallback
        rc, _, _ = run_cmd(self.kernel, "nvim ~/hello_nvim.txt", stdin_text="Hello from Neovim!\n")
        self.assertEqual(rc, 0)

        # 4. Verify file exists and contains edited content
        rc, out, _ = run_cmd(self.kernel, "cat ~/hello_nvim.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "Hello from Neovim!")

        # 5. Remove neovim and unused dependencies (-Rns)
        rc, _, _ = run_cmd(self.kernel, "sudo pacman -Rns --noconfirm neovim")
        self.assertEqual(rc, 0)
        self.assertFalse(self.kernel.pacman.db.is_installed("neovim"))
        self.assertFalse(self.kernel.pacman.db.is_installed("luajit"))

        # 6. Verify nvim command is unavailable again
        rc, _, err = run_cmd(self.kernel, "nvim")
        self.assertEqual(rc, 127)
        self.assertIn("command not found", err)

        # 7-9. Restart environment and verify original clean state
        restarted = ArchOSKernel()
        self.assertFalse(restarted.vfs.exists("/home/user/hello_nvim.txt"))
        self.assertFalse(restarted.pacman.db.is_installed("neovim"))

    def test_services_and_networking_integration(self) -> None:
        # Install nginx and verify service lifecycle + curl integration
        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm nginx")
        self.assertEqual(rc, 0, err)

        # Initially stopped -> curl localhost refused
        rc, _, err = run_cmd(self.kernel, "curl http://localhost")
        self.assertNotEqual(rc, 0)
        self.assertIn("Connection refused", err)

        # Start nginx -> curl succeeds & ss shows port 80
        rc, _, _ = run_cmd(self.kernel, "sudo systemctl start nginx")
        self.assertEqual(rc, 0)
        rc, out, _ = run_cmd(self.kernel, "curl http://localhost")
        self.assertEqual(rc, 0)
        self.assertIn("Welcome to nginx", out)

        rc, out, _ = run_cmd(self.kernel, "ss")
        self.assertEqual(rc, 0)
        self.assertIn(":80", out)

    def test_xfce_installation_xinitrc_and_xfconf_xml(self) -> None:
        # Before installing Xorg/XFCE4, startx fails cleanly
        rc, _, err = run_cmd(self.kernel, "startx")
        self.assertNotEqual(rc, 0)

        # Install full XFCE4 stack and goodies via pacman
        rc, _, err = run_cmd(
            self.kernel,
            "sudo pacman -S --noconfirm xfce4 xfce4-goodies xorg-server xorg-xinit shelly",
        )
        self.assertEqual(rc, 0, err)

        for pkg in ("xfce4", "xfce4-goodies", "xfwm4", "xfce4-panel", "xfdesktop", "thunar", "mousepad", "shelly", "xorg-xinit"):
            self.assertTrue(self.kernel.pacman.db.is_installed(pkg), f"{pkg} should be installed")

        for bin_path in ("/usr/bin/startx", "/usr/bin/startx.sh", "/usr/bin/startxfce4", "/usr/bin/xfwm4", "/usr/bin/thunar", "/usr/bin/shelly"):
            self.assertTrue(self.kernel.vfs.isfile(bin_path), f"Missing binary {bin_path}")

        # .xinitrc parsing
        from archos.desktop.session import DesktopSession, parse_xinitrc

        rc, _, err = run_cmd(self.kernel, 'echo "export XDG_SESSION_TYPE=x11\nexec startxfce4" > ~/.xinitrc')
        self.assertEqual(rc, 0, err)
        raw_xinitrc = self.kernel.vfs.read_file("/home/user/.xinitrc", bypass_perm=True)
        env_up, target = parse_xinitrc(raw_xinitrc)
        self.assertEqual(env_up.get("XDG_SESSION_TYPE"), "x11")
        self.assertEqual(target, "startxfce4")

        # Initialize desktop session -> creates ~/.config/xfce4/ XML hierarchy
        sess = DesktopSession(self.kernel)
        xml_dir = "/home/user/.config/xfce4/xfconf/xfce-perchannel-xml"
        for ch in ("xfce4-panel", "xfwm4", "xsettings", "xfce4-desktop", "xfce4-session", "xfce4-power-manager"):
            self.assertTrue(self.kernel.vfs.isfile(f"{xml_dir}/{ch}.xml"), f"Missing {ch}.xml")

        # xfconf-query CLI queries and mutates XML config
        rc, _, err = run_cmd(self.kernel, "xfconf-query -c xfce4-panel -p /panels/panel-1/position -s bottom")
        self.assertEqual(rc, 0, err)
        rc, out, _ = run_cmd(self.kernel, "xfconf-query -c xfce4-panel -p /panels/panel-1/position")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "bottom")

        # Panel customization via DesktopSession events persists to XML
        sess.dispatch_event({"type": "panel.togglePlugin", "payload": {"plugin": "showdesktop"}})
        self.assertIn("showdesktop", sess.xfconf.get_snapshot()["panel"]["plugins"])
        sess.dispatch_event({"type": "session.logout", "payload": {"action": "logout"}})
        self.assertFalse(sess.active)

    def test_xfwm4_windows_and_xfce_applications_vfs_integration(self) -> None:
        from archos.desktop.session import DesktopSession

        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xfce4-goodies xorg-server xorg-xinit")
        self.assertEqual(rc, 0, err)

        sess = DesktopSession(self.kernel)

        # Launch Thunar -> create folder via UI action -> verify in VFS & desktop icons
        win_thunar = sess.launch_app("thunar", args=["/home/user/Desktop"])
        self.assertIsNotNone(win_thunar)
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_thunar.id, "action": "mkdir", "name": "Projects"}})
        self.assertTrue(self.kernel.vfs.isdir("/home/user/Desktop/Projects"))
        self.assertTrue(any(ic["name"] == "Projects" for ic in sess.desktop_icons))

        # Launch Mousepad -> write and save file -> read back via cat
        win_pad = sess.launch_app("mousepad")
        self.assertIsNotNone(win_pad)
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_pad.id, "action": "updateContent", "content": "XFCE note line 1\n"}})
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_pad.id, "action": "saveAs", "path": "~/xfce_note.txt"}})
        rc, out, _ = run_cmd(self.kernel, "cat ~/xfce_note.txt")
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "XFCE note line 1")

        # Launch xfce4-terminal -> run command -> writes into VFS
        win_term = sess.launch_app("xfce4-terminal")
        self.assertIsNotNone(win_term)
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "echo gui_term_ok > ~/from_xfce_term.txt"}})
        self.assertTrue(self.kernel.vfs.isfile("/home/user/from_xfce_term.txt"))

        # Launch Settings -> switch dark theme & workspace count
        win_set = sess.launch_app("xfce4-appearance-settings")
        self.assertIsNotNone(win_set)
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_set.id, "action": "updateXfconf", "channel": "xsettings", "prop": "/Net/ThemeName", "value": "Arc-Dark"}})
        self.assertTrue(sess.xfconf.get_snapshot()["appearance"]["darkMode"])
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_set.id, "action": "updateXfconf", "channel": "xfwm4", "prop": "/general/workspace_count", "value": 6}})
        self.assertEqual(sess.wm.workspace_count, 6)

        # XFWM4 move, resize, snap, minimize, maximize, workspace switching, Alt+Tab
        sess.dispatch_event({"type": "wm.snap", "payload": {"winId": win_pad.id, "side": "left", "screenW": 1280, "screenH": 720}})
        self.assertEqual(win_pad.snap, "left")
        self.assertEqual(win_pad.width, 640)
        sess.dispatch_event({"type": "wm.altTab", "payload": {"reverse": False}})
        self.assertIsNotNone(sess.wm.focused_id)
        sess.dispatch_event({"type": "wm.switchWorkspace", "payload": {"workspace": 2}})
        self.assertEqual(sess.wm.active_workspace, 2)

        # Orage calendar + Screenshooter + Ristretto
        win_orage = sess.launch_app("orage")
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_orage.id, "action": "addEvent", "title": "Kernel Build", "date": "2026-12-06", "time": "15:30"}})
        self.assertTrue(any(e["title"] == "Kernel Build" for e in sess.xfconf.get_orage_events()))

        win_shot = sess.launch_app("xfce4-screenshooter")
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_shot.id, "action": "capture"}})
        saved_shot = win_shot.data.get("lastSaved", "")
        self.assertTrue(saved_shot.endswith(".svg"))
        self.assertTrue(self.kernel.vfs.isfile(saved_shot))

        win_ris = sess.launch_app("ristretto")
        sess.dispatch_event({"type": "app.action", "payload": {"winId": win_ris.id, "action": "setAsWallpaper"}})
        self.assertTrue(sess.xfconf.get_snapshot()["desktop"]["wallpaper"].endswith(".svg"))

    def test_shelly_gui_app_store_end_to_end_pacman_integration(self) -> None:
        from archos.applications.shelly import ShellyController
        from archos.desktop.session import DesktopSession

        # 1. Install Shelly via pacman
        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm shelly")
        self.assertEqual(rc, 0, err)
        self.assertTrue(self.kernel.vfs.isfile("/usr/bin/shelly"))
        self.assertTrue(self.kernel.vfs.isfile("/usr/share/applications/shelly.desktop"))

        # 2. Launch Shelly controller and verify 10 dynamic categories
        shelly = ShellyController(self.kernel)
        st = shelly.get_state()
        self.assertEqual(len(st["categories"]), 10)
        self.assertEqual(st["updatesCount"], len(self.kernel.resolver.find_upgrades()))
        self.assertGreaterEqual(st["updatesCount"], 1)

        # 3. Search firefox and inspect details
        shelly.handle_action("search", {"query": "firefox"})
        st = shelly.get_state()
        self.assertTrue(any(p["name"] == "firefox" for p in st["results"]))

        shelly.handle_action("openDetails", {"package": "firefox"})
        st = shelly.get_state()
        self.assertEqual(st["detail"]["name"], "firefox")
        self.assertFalse(st["detail"]["installed"])

        # 4. Install firefox through Shelly -> updates pacman DB, VFS, and XFCE app menu
        shelly.handle_action("prepareInstall", {"package": "firefox"})
        self.assertIsNotNone(shelly.get_state()["pendingAction"])
        shelly.handle_action("confirmTransaction")
        self.assertIsNone(shelly.get_state()["errorMessage"])
        self.assertTrue(self.kernel.pacman.db.is_installed("firefox"))
        self.assertTrue(self.kernel.vfs.isfile("/usr/bin/firefox"))
        self.assertTrue(self.kernel.vfs.isfile("/usr/share/applications/firefox.desktop"))

        sess = DesktopSession(self.kernel)
        self.assertTrue(any(a["bin"] == "firefox" for a in sess.scan_applications()))

        # 5. Remove firefox via Shelly -> pacman -Q fails & binary removed
        shelly.handle_action("prepareRemove", {"package": "firefox"})
        shelly.handle_action("confirmTransaction")
        self.assertFalse(self.kernel.pacman.db.is_installed("firefox"))
        self.assertFalse(self.kernel.vfs.isfile("/usr/bin/firefox"))

        rc, _, _ = run_cmd(self.kernel, "pacman -Q firefox")
        self.assertNotEqual(rc, 0)

        # 6. Conflict & insufficient disk space error handling
        shelly.handle_action("prepareInstall", {"package": "iptables-nft"})
        self.assertIn("conflict", (shelly.get_state()["errorMessage"] or "").lower())

        orig_disk = self.kernel.config.disk_total_kb
        self.kernel.config.disk_total_kb = 1  # Force insufficient simulated disk space
        try:
            shelly.handle_action("prepareInstall", {"package": "blender"})
            self.assertIn("disk space", (shelly.get_state()["errorMessage"] or "").lower())
        finally:
            self.kernel.config.disk_total_kb = orig_disk

    def test_xfce_terminal_interactive_ansi_and_wm_rebalance_behaviors(self) -> None:
        import sys
        from unittest.mock import patch
        from archos.desktop.session import DesktopSession

        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xorg-server xorg-xinit")
        self.assertEqual(rc, 0, err)

        sess = DesktopSession(self.kernel)
        setattr(self.kernel, "_active_desktop_session", sess)
        try:
            win_term = sess.launch_app("xfce4-terminal")
            self.assertIsNotNone(win_term)

            # 1. Commands preserve ANSI SGR colors via is_tty=True
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "fastfetch"}})
            joined = "\n".join(win_term.data["lines"])
            self.assertIn("\x1b[", joined)
            self.assertIn("ArchOS", joined)

            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "ls -la /etc"}})
            self.assertTrue(any("pacman.conf" in ln for ln in win_term.data["lines"]))

            # 2. Persistent cwd across consecutive commands in xfce4-terminal
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "cd /etc"}})
            self.assertEqual(win_term.data["cwd"], "/etc")
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "pwd"}})
            self.assertEqual(win_term.data["lines"][-1], "/etc")

            # 3. Fullscreen TTY apps degrade safely without blocking even when stdin/stdout isatty() is True
            with patch.object(sys.stdin, "isatty", return_value=True), patch.object(sys.stdout, "isatty", return_value=True):
                sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "htop"}})
            self.assertTrue(any("Tasks:" in ln or "htop" in ln for ln in win_term.data["lines"]))

            # 4. Launching a GUI app from terminal opens on active XFCE desktop instead of blocking
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "thunar /etc"}})
            self.assertTrue(any(w.app_id == "thunar" for w in sess.wm.windows))

            # 5. Interrupt (^C), empty Enter, and Clear
            before_len = len(win_term.data["lines"])
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "interrupt", "input": "sleep 99"}})
            self.assertEqual(len(win_term.data["lines"]), before_len + 1)
            self.assertIn("^C", win_term.data["lines"][-1])

            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": ""}})
            self.assertEqual(len(win_term.data["lines"]), before_len + 2)

            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "clear"}})
            self.assertEqual(win_term.data["lines"], [])

            # 6. XFWM4 bounded z-index rebalancing, minimize/restore, maximize/drag-unmaximize, atomic resize
            win_other = sess.wm.windows[-1]
            for i in range(60):
                sess.dispatch_event({"type": "wm.focus", "payload": {"winId": win_term.id if i % 2 == 0 else win_other.id}})
            self.assertLessEqual(max(w.z_index for w in sess.wm.windows), 10 + len(sess.wm.windows))

            sess.dispatch_event({"type": "wm.maximize", "payload": {"winId": win_term.id}})
            self.assertTrue(win_term.maximized)
            sess.dispatch_event({"type": "wm.move", "payload": {"winId": win_term.id, "x": 120, "y": 40}})
            self.assertFalse(win_term.maximized)
            self.assertEqual((win_term.x, win_term.y), (120, 40))

            sess.dispatch_event({"type": "wm.resize", "payload": {"winId": win_term.id, "x": 90, "y": 40, "width": 680, "height": 410}})
            self.assertEqual((win_term.x, win_term.y, win_term.width, win_term.height), (90, 40, 680, 410))

            sess.dispatch_event({"type": "wm.minimize", "payload": {"winId": win_term.id}})
            self.assertTrue(win_term.minimized)
            sess.dispatch_event({"type": "wm.toggleTask", "payload": {"winId": win_term.id}})
            self.assertFalse(win_term.minimized)
            self.assertEqual(sess.wm.focused_id, win_term.id)
        finally:
            setattr(self.kernel, "_active_desktop_session", None)

    def test_single_action_cross_app_and_vfs_synchronization(self) -> None:
        from archos.desktop.session import DesktopSession

        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xfce4-goodies xorg-server xorg-xinit shelly")
        self.assertEqual(rc, 0, err)

        sess = DesktopSession(self.kernel)
        setattr(self.kernel, "_active_desktop_session", sess)
        try:
            # 1. Open Thunar at /home/user/Desktop and xfce4-terminal + settings + power-manager
            win_thunar = sess.launch_app("thunar", args=["/home/user/Desktop"])
            win_term = sess.launch_app("xfce4-terminal")
            win_settings = sess.launch_app("xfce4-settings-manager")
            win_power = sess.launch_app("xfce4-power-manager")
            self.assertIsNotNone(win_thunar)
            self.assertIsNotNone(win_term)
            self.assertIsNotNone(win_settings)
            self.assertIsNotNone(win_power)

            # 2. Single command in terminal creates directory & file -> Thunar & desktop icons update immediately
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": win_term.id, "action": "runCommand", "command": "mkdir -p ~/Desktop/SyncDir && touch ~/Desktop/sync_file.txt"},
            })
            thunar_names = {e["name"] for e in win_thunar.data["entries"]}
            self.assertIn("SyncDir", thunar_names)
            self.assertIn("sync_file.txt", thunar_names)
            self.assertTrue(any(ic["name"] == "SyncDir" for ic in sess.desktop_icons))

            # 3. Single delete action in Thunar -> terminal immediately observes deletion
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": win_thunar.id, "action": "delete", "path": "/home/user/Desktop/SyncDir"},
            })
            self.assertNotIn("SyncDir", {e["name"] for e in win_thunar.data["entries"]})
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": win_term.id, "action": "runCommand", "command": "test -d ~/Desktop/SyncDir && echo EXISTS || echo GONE"},
            })
            self.assertEqual(win_term.data["lines"][-1], "GONE")

            # 4. Terminal deletes directory currently open in Thunar -> Thunar immediately falls back to existing parent
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_thunar.id, "action": "mkdir", "name": "TempSub"}})
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_thunar.id, "action": "navigate", "path": "/home/user/Desktop/TempSub"}})
            self.assertEqual(win_thunar.data["path"], "/home/user/Desktop/TempSub")
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "rm -rf ~/Desktop/TempSub"}})
            self.assertEqual(win_thunar.data["path"], "/home/user/Desktop")

            # 5. Terminal xfconf-query updates workspace count & power profile -> WM, Settings, and Power Manager update immediately
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": win_term.id, "action": "runCommand", "command": "xfconf-query -c xfwm4 -p /general/workspace_count -s 6"},
            })
            self.assertEqual(sess.wm.workspace_count, 6)
            self.assertEqual(win_settings.data["snapshot"]["xfwm4"]["workspaceCount"], 6)

            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": win_settings.id, "action": "updateXfconf", "channel": "xfce4-power-manager", "prop": "/xfce4-power-manager/power-profile", "value": "performance"},
            })
            self.assertEqual(win_power.data["power"]["profile"], "performance")

            # 6. Install a package in terminal -> Shelly, desktop app menu, and Thunar (/usr/bin) update immediately
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_thunar.id, "action": "navigate", "path": "/usr/bin"}})
            sess.dispatch_event({"type": "app.action", "payload": {"winId": win_term.id, "action": "runCommand", "command": "sudo pacman -S --noconfirm firefox"}})
            self.assertIn("firefox", {e["name"] for e in win_thunar.data["entries"]})
            self.assertTrue(any(a["bin"] == "firefox" for a in sess.scan_applications()))

            # 7. Workspace switch, minimize/restore, close happen immediately on single event
            sess.dispatch_event({"type": "wm.switchWorkspace", "payload": {"workspace": 3}})
            self.assertEqual(sess.wm.active_workspace, 3)
            self.assertIsNone(sess.wm.focused_id)
            sess.dispatch_event({"type": "wm.switchWorkspace", "payload": {"workspace": 0}})
            sess.dispatch_event({"type": "wm.close", "payload": {"winId": win_power.id}})
            self.assertIsNone(sess.wm.get(win_power.id))
        finally:
            setattr(self.kernel, "_active_desktop_session", None)

    def test_xfce_terminal_full_interactive_workflow_completion_history_and_editors(self) -> None:
        from archos.desktop.session import DesktopSession

        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xorg-server xorg-xinit")
        self.assertEqual(rc, 0, err)

        # Seed CLI history before launching XFCE
        u = self.kernel.users.current_user
        self.kernel.shell.history.add("uname -a", u.home, u.uid, u.gid)

        sess = DesktopSession(self.kernel)
        setattr(self.kernel, "_active_desktop_session", sess)
        try:
            t1 = sess.launch_app("xfce4-terminal")
            t2 = sess.launch_app("xfce4-terminal")
            thunar = sess.launch_app("thunar", args=["/home/user"])
            self.assertIsNotNone(t1)
            self.assertIsNotNone(t2)
            self.assertIsNotNone(thunar)

            def term_run(win, cmd: str) -> None:
                sess.dispatch_event({"type": "app.action", "payload": {"winId": win.id, "action": "runCommand", "command": cmd}})

            # Shared CLI history visible immediately in newly opened terminal
            self.assertIn("uname -a", t1.data["history"])

            # Core workflow: pwd, mkdir, cd, touch, echo >, cat, ls -la
            term_run(t1, "pwd")
            self.assertEqual(t1.data["lines"][-1], "/home/user")
            term_run(t1, "mkdir -p ~/Projects/Demo")
            term_run(t1, "cd ~/Projects/Demo")
            self.assertEqual(t1.data["cwd"], "/home/user/Projects/Demo")
            # Shared shell state CWD updated for CLI/new terminals while t2 keeps its own cwd
            self.assertEqual(self.kernel.shell.state.cwd, "/home/user/Projects/Demo")
            self.assertEqual(t2.data["cwd"], "/home/user")

            term_run(t1, "touch hello.txt")
            term_run(t1, 'echo "Hello from ArchOS" > hello.txt')
            term_run(t1, "cat hello.txt")
            self.assertEqual(t1.data["lines"][-1], "Hello from ArchOS")

            # Append, input redirection, pipes, chaining, variables, aliases
            term_run(t1, 'echo "Second line" >> hello.txt')
            term_run(t1, "cat < hello.txt | grep ArchOS | wc -l")
            self.assertEqual(t1.data["lines"][-1].strip(), "1")
            term_run(t1, "alias greet='echo hi_alias' && greet")
            self.assertEqual(t1.data["lines"][-1], "hi_alias")
            term_run(t1, "cd - >/dev/null && pwd")
            self.assertEqual(t1.data["lines"][-1], "/home/user")
            term_run(t1, "cd ~/Projects/Demo")

            # Shared history across both terminals and `history` builtin
            self.assertIn("cat hello.txt", t2.data["history"])
            term_run(t2, "history | tail -n 5")
            self.assertTrue(any("cd ~/Projects/Demo" in ln for ln in t2.data["lines"][-6:]))

            # Tab completion: single path match
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": t1.id, "action": "complete", "input": "cat hel", "cursorPos": 7},
            })
            self.assertIsNotNone(t1.data["completion"])
            self.assertEqual(t1.data["completion"]["input"], "cat hello.txt ")
            self.assertEqual(t1.data["completion"]["cursorPos"], len("cat hello.txt "))

            # Tab completion: command + $VAR + multiple candidates list
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": t1.id, "action": "complete", "input": "echo $HOSTN", "cursorPos": 11},
            })
            self.assertEqual(t1.data["completion"]["input"], "echo $HOSTNAME ")

            before_lines = len(t1.data["lines"])
            term_run(t1, "touch alpha.txt beta.txt")
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": t1.id, "action": "complete", "input": "cat ", "cursorPos": 4},
            })
            self.assertGreater(len(t1.data["lines"]), before_lines)
            self.assertTrue(any("alpha.txt" in ln and "hello.txt" in ln for ln in t1.data["lines"][-5:]))

            # Multiline continuation & Ctrl+C interrupt
            term_run(t1, 'echo "unclosed')
            self.assertTrue(bool(t1.data["pendingBuffer"]))
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": t1.id, "action": "interrupt", "input": "still typing"},
            })
            self.assertEqual(t1.data["pendingBuffer"], "")
            self.assertEqual(t1.data["lastExitCode"], 130)
            self.assertIn("^C", t1.data["lines"][-1])

            # Interactive nano editor opens, saves directly to VFS, syncs with Thunar, and closes
            sess.dispatch_event({"type": "app.action", "payload": {"winId": thunar.id, "action": "navigate", "path": "/home/user/Projects/Demo"}})
            term_run(t1, "nano edited.txt")
            self.assertIsNotNone(t1.data["editor"])
            self.assertEqual(t1.data["editor"]["kind"], "nano")
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": t1.id, "action": "editorSave", "path": "edited.txt", "content": "Saved from nano", "closeAfter": True},
            })
            self.assertIsNone(t1.data["editor"])
            self.assertIn("edited.txt", {e["name"] for e in thunar.data["entries"]})
            term_run(t1, "cat edited.txt")
            self.assertEqual(t1.data["lines"][-1], "Saved from nano")

            # Installing vim via pacman enables interactive vim embedded editor
            term_run(t1, "sudo pacman -S --noconfirm vim")
            term_run(t1, "vim hello.txt")
            self.assertIsNotNone(t1.data["editor"])
            self.assertEqual(t1.data["editor"]["kind"], "vim")
            self.assertIn("Hello from ArchOS", t1.data["editor"]["content"])
            sess.dispatch_event({
                "type": "app.action",
                "payload": {"winId": t1.id, "action": "editorSave", "path": "hello.txt", "content": "Edited in vim", "closeAfter": True},
            })
            self.assertIsNone(t1.data["editor"])
            term_run(t1, "cat hello.txt")
            self.assertEqual(t1.data["lines"][-1], "Edited in vim")

            # Thunar deletion immediately visible in terminal
            sess.dispatch_event({"type": "app.action", "payload": {"winId": thunar.id, "action": "delete", "path": "/home/user/Projects/Demo/edited.txt"}})
            term_run(t1, "ls")
            self.assertNotIn("edited.txt", t1.data["lines"][-1])

            # Ctrl+D (EOF) closes t2; chained `exit 0` closes t1
            sess.dispatch_event({"type": "app.action", "payload": {"winId": t2.id, "action": "eof"}})
            self.assertIsNone(sess.wm.get(t2.id))
            term_run(t1, "true && exit 0")
            self.assertIsNone(sess.wm.get(t1.id))
        finally:
            setattr(self.kernel, "_active_desktop_session", None)

    def test_papirus_icon_theme_switcher_end_to_end_and_idempotency(self) -> None:
        from archos.desktop.session import DesktopSession

        rc_xfce, _, err_xfce = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xorg-server xorg-xinit")
        self.assertEqual(rc_xfce, 0, err_xfce)

        u = self.kernel.users.current_user
        gids = self.kernel.users.get_user_gids(u.username)

        # Pre-seed existing GTK 3 config to ensure existing keys are preserved
        self.kernel.vfs.makedirs(f"{u.home}/.config/gtk-3.0", mode=0o755, uid=u.uid, gid=u.gid, exist_ok=True, bypass_perm=True)
        self.kernel.vfs.write_file(
            f"{u.home}/.config/gtk-3.0/settings.ini",
            "[Settings]\ngtk-font-name = Noto Sans 10\ngtk-application-prefer-dark-theme = 1\n",
            mode=0o644,
            uid=u.uid,
            gid=u.gid,
            gids=gids,
            bypass_perm=True,
        )

        # Phase 1: Discovery before install
        rc, out, err = run_cmd(self.kernel, "xfce-papirus-switch --inspect")
        self.assertEqual(rc, 0, err)
        self.assertIn("not installed", out)

        # Phase 2 & 3: Switch to Papirus-Dark with teal folder color + Flatpak override
        sess = DesktopSession(self.kernel)
        setattr(self.kernel, "_active_desktop_session", sess)
        try:
            rc, out, err = run_cmd(self.kernel, "xfce-papirus-switch --theme Papirus-Dark --color teal --flatpak")
            self.assertEqual(rc, 0, err)
            self.assertIn("[VERIFIED] /Net/IconThemeName=Papirus-Dark", out)
            self.assertIn("hardcode-tray", out)

            # Base Papirus and Papirus-Dark both installed
            self.assertTrue(self.kernel.vfs.exists("/usr/share/icons/Papirus/index.theme"))
            self.assertTrue(self.kernel.vfs.exists("/usr/share/icons/Papirus-Dark/index.theme"))
            self.assertTrue(self.kernel.vfs.exists("/usr/share/icons/Papirus-Light/index.theme"))

            # Xfconf verification via CLI
            rc, q_out, err = run_cmd(self.kernel, "xfconf-query -c xsettings -p /Net/IconThemeName")
            self.assertEqual(rc, 0, err)
            self.assertEqual(q_out.strip(), "Papirus-Dark")

            # Live DesktopSession snapshot updated
            snap = sess.serialize()["xfconf"]
            self.assertEqual(snap["appearance"]["iconTheme"], "Papirus-Dark")
            self.assertEqual(snap["appearance"]["folderColor"], "teal")
            self.assertEqual(snap["panel"]["systrayIconSize"], 24)
            self.assertFalse(snap["panel"]["systrayShowFrame"])
            self.assertEqual(snap["thunar"]["shortcutsIconSize"], "THUNAR_ICON_SIZE_16")

            # GTK 2/3/4 sync preserved existing keys
            gtk3 = self.kernel.vfs.read_file(f"{u.home}/.config/gtk-3.0/settings.ini", bypass_perm=True)
            gtk4 = self.kernel.vfs.read_file(f"{u.home}/.config/gtk-4.0/settings.ini", bypass_perm=True)
            gtk2 = self.kernel.vfs.read_file(f"{u.home}/.gtkrc-2.0", bypass_perm=True)
            self.assertIn("gtk-icon-theme-name = Papirus-Dark", gtk3)
            self.assertIn("gtk-font-name = Noto Sans 10", gtk3)
            self.assertIn("gtk-icon-theme-name = Papirus-Dark", gtk4)
            self.assertIn('gtk-icon-theme-name="Papirus-Dark"', gtk2)

            # Non-zero icon-theme.cache created for theme, base Papirus, and hicolor
            for cdir in ("/usr/share/icons/Papirus-Dark", "/usr/share/icons/Papirus", "/usr/share/icons/hicolor"):
                cpath = f"{cdir}/icon-theme.cache"
                self.assertTrue(self.kernel.vfs.exists(cpath), cpath)
                self.assertGreater(len(self.kernel.vfs.read_file(cpath, bypass_perm=True)), 0)

            # Flatpak override created
            self.assertTrue(self.kernel.vfs.exists(f"{u.home}/.local/share/flatpak/overrides/global"))

            # Idempotency & zero orphan daemons on re-run
            rc2, _, err2 = run_cmd(self.kernel, "xfce-papirus-switch --theme Papirus-Dark --color teal")
            self.assertEqual(rc2, 0, err2)
            procs = [p.command for p in self.kernel.processes.list_processes()]
            self.assertEqual(procs.count("xfsettingsd"), 1)
            self.assertEqual(procs.count("xfce4-panel"), 1)

            # Individual commands work directly: papirus-folders, xfconf-query --create -t string, gtk-update-icon-cache
            rc3, _, err3 = run_cmd(self.kernel, "papirus-folders -C nordic --theme Papirus-Light")
            self.assertEqual(rc3, 0, err3)
            rc4, _, err4 = run_cmd(self.kernel, "xfconf-query -c xsettings -p /Net/IconThemeName -s Papirus-Light --create -t string")
            self.assertEqual(rc4, 0, err4)
            rc5, _, err5 = run_cmd(self.kernel, "gtk-update-icon-cache -f -t /usr/share/icons/Papirus-Light")
            self.assertEqual(rc5, 0, err5)
            self.assertEqual(sess.serialize()["xfconf"]["appearance"]["iconTheme"], "Papirus-Light")
            self.assertEqual(sess.serialize()["xfconf"]["appearance"]["folderColor"], "nordic")
        finally:
            setattr(self.kernel, "_active_desktop_session", None)


    def test_xfce_touchscreen_diagnosis_fix_and_reload_resiliency(self) -> None:
        rc_xfce, _, err_xfce = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xorg-server xorg-xinit")
        self.assertEqual(rc_xfce, 0, err_xfce)

        u = self.kernel.users.current_user

        # 1. Verify evtest and xinput list enumerate the virtual touchscreen
        rc, ev_out, err = run_cmd(self.kernel, "evtest /dev/input/event3")
        self.assertEqual(rc, 0, err)
        self.assertIn("BTN_TOUCH", ev_out)

        rc, list_out, err = run_cmd(self.kernel, "xinput list")
        self.assertEqual(rc, 0, err)
        self.assertIn("ArchOS Virtual Touchscreen", list_out)
        self.assertIn("id=11", list_out)

        # 2. Simulate broken XFCE touchscreen state in Xfconf pointers channel
        rc, _, err = run_cmd(
            self.kernel,
            'xfconf-query -c pointers -p "/Pointers/ArchOS Virtual Touchscreen/Properties/Device_Enabled" -s 0',
        )
        self.assertEqual(rc, 0, err)
        rc, _, err = run_cmd(
            self.kernel,
            'xfconf-query -c pointers -p "/Pointers/ArchOS Virtual Touchscreen/Properties/libinput_Tapping_Enabled" -s 0',
        )
        self.assertEqual(rc, 0, err)
        rc, _, err = run_cmd(
            self.kernel,
            'xfconf-query -c pointers -p "/Pointers/ArchOS Virtual Touchscreen/Output" -s ""',
        )
        self.assertEqual(rc, 0, err)

        # Confirm xinput test reports disabled and emits no ButtonPress
        rc_bad, bad_out, _ = run_cmd(self.kernel, "xinput test 11")
        self.assertNotEqual(rc_bad, 0)
        self.assertIn("disabled", bad_out.lower())
        self.assertNotIn("button press   1", bad_out)

        # Inspect mode reports issues without modifying config
        rc_insp, insp_out, err = run_cmd(self.kernel, "xfce-fix-touchscreen --inspect")
        self.assertEqual(rc_insp, 0, err)
        self.assertIn("Device_Enabled=0", insp_out)
        self.assertIn("libinput_Tapping_Enabled=0", insp_out)

        # 3. Apply permanent fix
        rc_fix, fix_out, err = run_cmd(self.kernel, "xfce-fix-touchscreen")
        self.assertEqual(rc_fix, 0, err)
        self.assertIn("[VERIFIED]", fix_out)

        # 4. Assert Xfconf pointers.xml, Xorg rule, and XFCE autostart entry persisted
        rc, q_en, _ = run_cmd(
            self.kernel,
            'xfconf-query -c pointers -p "/Pointers/ArchOS Virtual Touchscreen/Properties/Device_Enabled"',
        )
        self.assertEqual(rc, 0)
        self.assertEqual(q_en.strip(), "1")

        rc, q_tap, _ = run_cmd(
            self.kernel,
            'xfconf-query -c pointers -p "/Pointers/ArchOS Virtual Touchscreen/Properties/libinput_Tapping_Enabled"',
        )
        self.assertEqual(rc, 0)
        self.assertEqual(q_tap.strip(), "1")

        rc, q_out, _ = run_cmd(
            self.kernel,
            'xfconf-query -c pointers -p "/Pointers/ArchOS Virtual Touchscreen/Output"',
        )
        self.assertEqual(rc, 0)
        self.assertEqual(q_out.strip(), "Virtual-1")

        xorg_conf = self.kernel.vfs.read_file("/etc/X11/xorg.conf.d/99-touchscreen.conf", bypass_perm=True)
        self.assertIn('MatchIsTouchscreen "on"', xorg_conf)
        self.assertIn('Driver "libinput"', xorg_conf)
        self.assertIn('Option "Tapping" "on"', xorg_conf)

        autostart = self.kernel.vfs.read_file(f"{u.home}/.config/autostart/fix-touchscreen.desktop", bypass_perm=True)
        self.assertIn('ArchOS Virtual Touchscreen', autostart)
        self.assertIn("OnlyShowIn=XFCE;", autostart)

        # 5. Reload xfsettingsd --replace and verify resiliency + zero orphan daemons
        rc_rel, _, err = run_cmd(self.kernel, "xfsettingsd --replace")
        self.assertEqual(rc_rel, 0, err)
        procs = [p.command for p in self.kernel.processes.list_processes()]
        self.assertEqual(procs.count("xfsettingsd"), 1)

        rc_ok, ok_out, err = run_cmd(self.kernel, "xinput test 11")
        self.assertEqual(rc_ok, 0, err)
        self.assertIn("button press   1", ok_out)
        self.assertIn("button release 1", ok_out)


    def test_xfce_tui_mouse_parsing_hit_testing_and_button_callbacks(self) -> None:
        from archos.core.ansi import ANSI, parse_mouse_event
        from archos.desktop.session import DesktopSession
        from archos.desktop.tui_renderer import XfceTuiController

        # 1. Verify SGR 1006 and X10/1000 mouse escape sequence parsing (1-based coords)
        ev_press = parse_mouse_event("\x1b[<0;112;39M")
        self.assertIsNotNone(ev_press)
        assert ev_press is not None
        self.assertEqual((ev_press.kind, ev_press.button, ev_press.x, ev_press.y), ("BUTTON_PRESS", 0, 112, 39))

        ev_rel = parse_mouse_event("\x1b[<0;12;1m")
        self.assertIsNotNone(ev_rel)
        assert ev_rel is not None
        self.assertEqual((ev_rel.kind, ev_rel.x, ev_rel.y), ("BUTTON_RELEASE", 12, 1))

        ev_mod = parse_mouse_event("\x1b[<20;5;2M")  # shift(4) + ctrl(16)
        self.assertIsNotNone(ev_mod)
        assert ev_mod is not None
        self.assertTrue(ev_mod.shift and ev_mod.ctrl and not ev_mod.alt)

        ev_wheel = parse_mouse_event("\x1b[<65;10;5M")
        self.assertIsNotNone(ev_wheel)
        assert ev_wheel is not None
        self.assertEqual(ev_wheel.kind, "SCROLL_DOWN")

        ev_x10 = parse_mouse_event(bytes([0x1B, ord("["), ord("M"), 32, 32 + 15, 32 + 23]))
        self.assertIsNotNone(ev_x10)
        assert ev_x10 is not None
        self.assertEqual((ev_x10.kind, ev_x10.x, ev_x10.y), ("BUTTON_PRESS", 15, 23))

        # 2. Install base xfce4 only (mousepad, shelly, firefox, orage intentionally NOT installed yet)
        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xorg-server xorg-xinit")
        self.assertEqual(rc, 0, err)

        sess = DesktopSession(self.kernel)
        ctrl = XfceTuiController(sess)

        # 3. Render at 80x24 and verify 1-based inclusive bounding box edges (no off-by-one)
        ctrl.render(80, 24, clock_text="12:34")
        app_btn = ctrl.layout.get_region("panel:applications")
        self.assertIsNotNone(app_btn)
        assert app_btn is not None
        self.assertEqual(app_btn.y1, 1)
        self.assertEqual(app_btn.x1, 2)  # leading space at col 1, '[' at col 2
        self.assertIsNone(ctrl.layout.hit_test(app_btn.x1 - 1, 1))
        self.assertEqual(ctrl.layout.hit_test(app_btn.x1, 1), app_btn)
        self.assertEqual(ctrl.layout.hit_test(app_btn.x2, 1), app_btn)
        self.assertIsNone(ctrl.layout.hit_test(app_btn.x2 + 1, 1))
        self.assertIsNone(ctrl.layout.hit_test(app_btn.x1, 2))

        dock_term_80 = ctrl.layout.get_region("dock:terminal")
        self.assertIsNotNone(dock_term_80)
        assert dock_term_80 is not None
        self.assertEqual(dock_term_80.y1, 23)  # rows - 1

        # 4. Resize to 120x40 and verify dock & right panel buttons dynamically re-align
        ctrl.render(120, 40, clock_text="12:34")
        dock_term_120 = ctrl.layout.get_region("dock:terminal")
        clock_120 = ctrl.layout.get_region("panel:clock")
        self.assertIsNotNone(dock_term_120)
        self.assertIsNotNone(clock_120)
        assert dock_term_120 is not None and clock_120 is not None
        self.assertEqual(dock_term_120.y1, 39)  # 40 - 1
        self.assertGreater(dock_term_120.x1, dock_term_80.x1)  # re-centered on wider screen
        self.assertEqual(clock_120.x2, 119)  # right-aligned with 1-col trailing padding

        # 5. Click [Applications] via SGR 1006 escape sequence -> opens menu + sets visual press state
        flash = ctrl.handle_key(f"\x1b[<0;{app_btn.x1 + 2};1M", 120, 40)
        self.assertTrue(flash)
        self.assertTrue(ctrl.menu_open)
        self.assertEqual(ctrl.pressed_id, "panel:applications")
        frame_pressed = ctrl.render(120, 40, clock_text="12:34")
        self.assertIn(ANSI.REVERSE, frame_pressed)

        # Modal layer priority: clicking a menu item hits menu:thunar (LAYER_MODAL+1) and launches Thunar
        menu_thunar = ctrl.layout.get_region("menu:thunar")
        self.assertIsNotNone(menu_thunar)
        assert menu_thunar is not None
        ctrl.handle_key(f"\x1b[<0;{menu_thunar.x1 + 3};{menu_thunar.y1}M", 120, 40)
        self.assertFalse(ctrl.menu_open)
        self.assertTrue(any(w.app_id == "thunar" for w in sess.wm.windows))

        # 6. Click dock button for uninstalled app (mousepad) -> graceful notification, NOT silent failure
        ctrl.render(120, 40, clock_text="12:34")
        dock_edit = ctrl.layout.get_region("dock:mousepad")
        self.assertIsNotNone(dock_edit)
        assert dock_edit is not None
        before_notes = len(sess.notifications)
        res_missing = ctrl.handle_click(dock_edit.x1, dock_edit.y1, 120, 40)
        self.assertTrue(res_missing["handled"])
        self.assertTrue(res_missing.get("missing"))
        self.assertEqual(len(sess.notifications), before_notes + 1)
        self.assertIn("mousepad", sess.notifications[-1]["body"])
        self.assertIn("mousepad", ctrl.status_message)

        # 7. Install mousepad & shelly -> clicking their dock buttons now opens their windows cleanly
        rc, _, err = run_cmd(self.kernel, "sudo pacman -S --noconfirm mousepad shelly")
        self.assertEqual(rc, 0, err)
        ctrl.render(120, 40, clock_text="12:34")
        for reg_id, expected_app in (
            ("dock:terminal", "xfce4-terminal"),
            ("dock:mousepad", "mousepad"),
            ("dock:shelly", "shelly"),
        ):
            reg = ctrl.layout.get_region(reg_id)
            self.assertIsNotNone(reg, reg_id)
            assert reg is not None
            res = ctrl.handle_click(reg.x1 + 1, reg.y1, 120, 40)
            self.assertTrue(res["handled"], reg_id)
            self.assertTrue(any(w.app_id == expected_app for w in sess.wm.windows), expected_app)
            ctrl.render(120, 40, clock_text="12:34")

        # 8. Taskbar button click minimizes focused window, remains visible, and restores on second click
        focused_id = sess.wm.focused_id
        self.assertIsNotNone(focused_id)
        assert focused_id is not None
        task_reg = ctrl.layout.get_region(f"task:{focused_id}")
        self.assertIsNotNone(task_reg)
        assert task_reg is not None
        ctrl.handle_click(task_reg.x1 + 1, 1, 120, 40)
        win_obj = sess.wm.get(focused_id)
        assert win_obj is not None
        self.assertTrue(win_obj.minimized)

        ctrl.render(120, 40, clock_text="12:34")
        task_reg_min = ctrl.layout.get_region(f"task:{focused_id}")
        self.assertIsNotNone(task_reg_min)  # minimized window stays clickable on taskbar
        assert task_reg_min is not None
        ctrl.handle_click(task_reg_min.x1 + 1, 1, 120, 40)
        self.assertFalse(win_obj.minimized)
        self.assertEqual(sess.wm.focused_id, focused_id)

        # 9. Workspace switcher, tray notifications Clear, clock popup, and unmapped action fallback
        ws2 = ctrl.layout.get_region("panel:ws:1")
        self.assertIsNotNone(ws2)
        assert ws2 is not None
        ctrl.handle_click(ws2.x1, 1, 120, 40)
        self.assertEqual(sess.wm.active_workspace, 1)

        ctrl.render(120, 40, clock_text="12:34")
        tray_reg = ctrl.layout.get_region("panel:tray")
        assert tray_reg is not None
        ctrl.handle_click(tray_reg.x1, 1, 120, 40)
        self.assertTrue(ctrl.tray_open)
        ctrl.render(120, 40, clock_text="12:34")
        clr_reg = ctrl.layout.get_region("tray:clear")
        assert clr_reg is not None
        ctrl.handle_click(clr_reg.x1, clr_reg.y1, 120, 40)
        self.assertEqual(len(sess.notifications), 0)

        ctrl.render(120, 40, clock_text="12:34")
        clk_reg = ctrl.layout.get_region("panel:clock")
        assert clk_reg is not None
        ctrl.handle_click(clk_reg.x1, 1, 120, 40)
        self.assertTrue(ctrl.clock_open)

        unmapped = sess.handle_click(5, 5, target={"id": "custom:x", "label": "Custom", "action": "unknown_op"})
        self.assertTrue(unmapped["handled"])
        self.assertTrue(unmapped.get("unmapped"))
        self.assertEqual(len(sess.notifications), 1)

        # 10. Keyboard fallback navigation (dismiss popup, focus dock, move right to Thunar, press Enter)
        ctrl.handle_key("ESC", 120, 40)
        self.assertFalse(ctrl.clock_open)
        before_wins = len(sess.wm.windows)
        ctrl.handle_key("d", 120, 40)
        ctrl.handle_key("RIGHT", 120, 40)
        ctrl.handle_key("ENTER", 120, 40)
        self.assertEqual(len(sess.wm.windows), before_wins + 1)
        self.assertEqual(sess.wm.windows[-1].app_id, "thunar")


    def test_archinstall_five_configurations_timing_failures_and_vfs(self) -> None:
        from archos.applications.archinstall import ArchInstallerController
        from archos.core.kernel import ArchOSKernel
        from archos.desktop.session import DesktopSession

        def drive_to_completion(ctrl: ArchInstallerController, step_dt: float = 0.5, max_steps: int = 1200) -> list[float]:
            seen_pcts: list[float] = []
            for _ in range(max_steps):
                if not ctrl.is_running():
                    break
                ctrl.tick(step_dt)
                seen_pcts.append(ctrl.get_state()["progress"]["overallPct"])
            return seen_pcts

        # 0. Verify all 3 entry points: CLI command, Applications -> System menu, Desktop shortcut
        self.assertTrue(self.kernel.vfs.isfile("/usr/bin/archinstall"))
        rc, out, err = run_cmd(self.kernel, "archinstall --dry-run")
        self.assertEqual(rc, 0, err)
        self.assertIn("ArchOS Installer Dry Run", out)

        rc_xfce, _, err_xfce = run_cmd(self.kernel, "sudo pacman -S --noconfirm xfce4 xorg-server xorg-xinit")
        self.assertEqual(rc_xfce, 0, err_xfce)
        sess = DesktopSession(self.kernel)
        apps = sess.scan_applications()
        inst_app = next((a for a in apps if a["bin"] == "archinstall"), None)
        self.assertIsNotNone(inst_app)
        assert inst_app is not None
        self.assertEqual(inst_app["name"], "ArchOS Installer")
        self.assertEqual(inst_app["category"], "System")
        self.assertTrue(any(ic["kind"] == "installer" and ic["name"] == "ArchOS Installer" for ic in sess.desktop_icons))

        # Launching desktop shortcut opens dedicated archinstall window
        sess.dispatch_event({"type": "desktop.openIcon", "payload": {"kind": "installer", "path": "/usr/share/applications/archinstall.desktop"}})
        self.assertTrue(any(w.app_id == "archinstall" for w in sess.wm.windows))

        # 1. Test all 5 required configurations on fresh ephemeral kernels
        configs = [
            ("minimal_cli", {"hostname": "arch-min", "username": "cliuser", "desktop": "minimal", "filesystem": "ext4", "bootMode": "bios", "bootloader": "grub", "selectedPackages": ["git"]}),
            ("xfce_base", {"hostname": "arch-xfce", "username": "xfceuser", "desktop": "xfce", "filesystem": "btrfs", "bootMode": "uefi", "bootloader": "systemd-boot", "selectedPackages": []}),
            ("kde_plasma", {"hostname": "arch-kde", "username": "kdeuser", "desktop": "kde", "filesystem": "xfs", "bootMode": "uefi", "bootloader": "refind", "selectedPackages": ["htop"]}),
            ("xfce_firefox_gimp", {"hostname": "arch-art", "username": "artist", "desktop": "xfce", "filesystem": "btrfs", "bootMode": "uefi", "bootloader": "grub", "selectedPackages": ["firefox", "gimp"]}),
            ("custom_selection", {"hostname": "arch-dev", "username": "devuser", "desktop": "i3", "filesystem": "btrfs", "bootMode": "uefi", "bootloader": "grub", "selectedPackages": ["neovim", "tmux", "rust", "vlc", "ufw"]}),
        ]
        summary_sizes: dict[str, tuple[int, int]] = {}
        for label, overrides in configs:
            k = ArchOSKernel()
            ctrl = ArchInstallerController(k)
            ctrl.update_config({**overrides, "downloadSpeedPreset": "fast", "installSpeedPreset": "fast"})
            plan = ctrl.resolve_plan()
            self.assertEqual(plan["conflicts"], [], label)
            self.assertEqual(plan["missing"], [], label)
            # Topological ordering & deduplication
            names = [t.name for t in plan["tasks"]]
            self.assertEqual(len(names), len(set(names)), f"duplicates in {label}")
            for idx, task in enumerate(plan["tasks"]):
                for dep in task.depends:
                    if dep in names:
                        self.assertLess(names.index(dep), idx, f"{dep} must precede {task.name} in {label}")
            # Non-identical package durations driven by size
            dl_durs = {round(t.download_duration_sec, 2) for t in plan["tasks"]}
            self.assertGreater(len(dl_durs), 3, label)

            ok, msg = ctrl.start_install()
            self.assertTrue(ok, f"{label}: {msg}")
            pcts = drive_to_completion(ctrl, step_dt=1.0, max_steps=600)
            self.assertEqual(ctrl.phase, "completed", f"{label} stuck at {ctrl.phase}")
            self.assertGreater(len(set(pcts)), 5, f"{label} progress did not update continuously")

            # Verify target root FHS directories inside shared ephemeral VFS
            for d in ("/mnt/etc", "/mnt/usr", "/mnt/var", "/mnt/home", "/mnt/boot", "/mnt/opt"):
                self.assertTrue(k.vfs.isdir(d), f"{label} missing {d}")
            self.assertEqual(k.vfs.read_file("/mnt/etc/hostname", bypass_perm=True).strip(), overrides["hostname"])
            self.assertTrue(k.vfs.isfile("/mnt/etc/fstab"))
            self.assertTrue(k.vfs.isfile("/mnt/etc/archinstall-manifest.json"))
            self.assertTrue(k.vfs.isfile("/mnt/var/log/archinstall.log"))

            # Verify shared Pacman DB updated with selected packages
            for sp in overrides["selectedPackages"]:
                self.assertTrue(k.pkg_db.is_installed(sp), f"{label} missing {sp} in pkg_db")

            summary_sizes[label] = (plan["packageCount"], plan["totalDownloadKb"])

        # Different configurations produce genuinely different package counts & download sizes
        self.assertLess(summary_sizes["minimal_cli"][0], summary_sizes["xfce_base"][0])
        self.assertLess(summary_sizes["xfce_base"][1], summary_sizes["xfce_firefox_gimp"][1])
        self.assertNotEqual(summary_sizes["kde_plasma"], summary_sizes["xfce_base"])

        # 2. Download speed directly scales estimated duration (slow >> fast)
        c_speed = ArchInstallerController(ArchOSKernel())
        c_speed.update_config({"downloadSpeedPreset": "custom", "customDownloadKibS": 512.0})
        slow_est = c_speed.resolve_plan()["estDownloadSec"]
        c_speed.update_config({"downloadSpeedPreset": "custom", "customDownloadKibS": 51200.0})
        fast_est = c_speed.resolve_plan()["estDownloadSec"]
        self.assertGreater(slow_est, fast_est * 10)

        # 3. Conflict detection & missing dependency detection never report success
        c_err = ArchInstallerController(ArchOSKernel())
        c_err.update_config({"selectedPackages": ["iptables", "iptables-nft"]})
        ok_c, msg_c = c_err.start_install()
        self.assertFalse(ok_c)
        self.assertEqual(c_err.phase, "failed")
        self.assertIn("conflict", msg_c.lower())

        c_miss = ArchInstallerController(ArchOSKernel())
        c_miss.update_config({"selectedPackages": ["definitely-not-a-real-pkg"]})
        ok_m, msg_m = c_miss.start_install()
        self.assertFalse(ok_m)
        self.assertEqual(c_miss.phase, "failed")
        self.assertIn("missing", msg_m.lower())

        # 4. Simulated download failure -> Retry -> Complete -> Simulated Reboot
        k_rel = ArchOSKernel()
        c_rel = ArchInstallerController(k_rel)
        c_rel.update_config({
            "hostname": "reborn-arch",
            "username": "neo",
            "desktop": "minimal",
            "selectedPackages": ["git"],
            "downloadSpeedPreset": "fast",
            "installSpeedPreset": "fast",
        })
        c_rel.start_install()
        # Advance into downloading phase
        for _ in range(10):
            c_rel.tick(0.4)
            if c_rel.phase == "downloading":
                break
        self.assertEqual(c_rel.phase, "downloading")
        c_rel.inject_download_failure()
        c_rel.tick(0.2)
        self.assertEqual(c_rel.phase, "failed")
        self.assertTrue(bool(c_rel.failed_package))

        ok_r, _ = c_rel.retry_failed()
        self.assertTrue(ok_r)
        self.assertEqual(c_rel.phase, "downloading")
        drive_to_completion(c_rel, step_dt=1.0, max_steps=400)
        self.assertEqual(c_rel.phase, "completed")

        reb = c_rel.reboot_into_installed()
        self.assertTrue(reb["ok"])
        self.assertEqual(k_rel.config.get_hostname(), "reborn-arch")
        self.assertIn("neo", k_rel.users.users)
        self.assertTrue(reb["exitToCli"])  # minimal CLI profile transitions to CLI

        # 5. Cancellation cleanly stops installation and preserves logs
        c_can = ArchInstallerController(ArchOSKernel())
        c_can.start_install()
        c_can.tick(0.5)
        c_can.cancel_install()
        self.assertEqual(c_can.phase, "cancelled")
        self.assertFalse(c_can.is_running())
        self.assertTrue(any("aborted" in ln.lower() for ln in c_can.logs))


if __name__ == "__main__":
    unittest.main()

