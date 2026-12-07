"""Central ArchOS Kernel coordinating VFS, users, processes, services, pacman, and shell."""

from __future__ import annotations

from archos.applications.editors import register_editor_commands
from archos.applications.file_managers import register_file_manager_commands
from archos.applications.monitors import register_monitor_commands
from archos.applications.tmux_sim import register_tmux_commands
from archos.desktop.gui_bridge import register_desktop_commands
from archos.commands.filesystem import register_filesystem_commands
from archos.commands.fun import register_fun_commands
from archos.commands.networking import register_networking_commands
from archos.commands.registry import CommandRegistry
from archos.commands.system import register_system_commands
from archos.commands.text import register_text_commands
from archos.commands.users import register_user_commands
from archos.commands.utilities import register_utility_commands
from archos.filesystem.virtual_fs import VirtualFileSystem
from archos.package_manager.database import PackageDatabase
from archos.package_manager.pacman import PacmanManager
from archos.package_manager.repositories import RepositoryManager
from archos.package_manager.resolver import DependencyResolver
from archos.package_manager.transactions import TransactionEngine
from archos.shell.shell import ArchShell
from archos.system.configuration import SystemConfig
from archos.system.processes import ProcessManager
from archos.system.services import ServiceManager
from archos.system.users import UserManager


class ArchOSKernel:
    """Cohesive in-memory Arch Linux environment simulator kernel."""

    def __init__(self) -> None:
        self._init_subsystems()

    def _init_subsystems(self) -> None:
        self.vfs = VirtualFileSystem()
        self.users = UserManager(self.vfs)
        self.processes = ProcessManager()
        self.services = ServiceManager(self.vfs, self.processes)
        self.config = SystemConfig(self.vfs, self.processes)

        self.repo_mgr = RepositoryManager()
        self.pkg_db = PackageDatabase(self.vfs, self.repo_mgr)
        self.resolver = DependencyResolver(self.pkg_db, self.repo_mgr)
        self.tx_engine = TransactionEngine(self.pkg_db, self.services)
        self.pacman = PacmanManager(self.pkg_db, self.repo_mgr, self.resolver, self.tx_engine)

        self.registry = CommandRegistry()
        self._register_all_commands()

        self.shell = ArchShell(self)

    def _register_all_commands(self) -> None:
        register_filesystem_commands(self.registry)
        register_text_commands(self.registry)
        register_system_commands(self.registry)
        register_user_commands(self.registry)
        register_networking_commands(self.registry)
        register_utility_commands(self.registry)
        register_fun_commands(self.registry)
        register_editor_commands(self.registry)
        register_monitor_commands(self.registry)
        register_file_manager_commands(self.registry)
        register_tmux_commands(self.registry)
        register_desktop_commands(self.registry)

    def reset_system(self) -> None:
        """Reset the entire simulated OS back to a clean initial boot state."""
        self._init_subsystems()
