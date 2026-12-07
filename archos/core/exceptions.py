"""Exception hierarchy for ArchOS."""


class ArchOSError(Exception):
    """Base exception for ArchOS simulator errors."""

    exit_code: int = 1


class VFSError(ArchOSError):
    """Base exception for virtual filesystem errors."""


class FileNotFoundVFSError(VFSError):
    """Raised when a path does not exist in the VFS."""

    def __init__(self, path: str, message: str = "No such file or directory"):
        self.path = path
        super().__init__(f"{path}: {message}")


class FileExistsVFSError(VFSError):
    """Raised when creating an entry that already exists."""

    def __init__(self, path: str, message: str = "File exists"):
        self.path = path
        super().__init__(f"{path}: {message}")


class NotADirectoryVFSError(VFSError):
    """Raised when a path component is not a directory."""

    def __init__(self, path: str):
        self.path = path
        super().__init__(f"{path}: Not a directory")


class IsADirectoryVFSError(VFSError):
    """Raised when a directory is accessed as a regular file."""

    def __init__(self, path: str):
        self.path = path
        super().__init__(f"{path}: Is a directory")


class DirectoryNotEmptyVFSError(VFSError):
    """Raised when removing a non-empty directory without recursion."""

    def __init__(self, path: str):
        self.path = path
        super().__init__(f"{path}: Directory not empty")


class PermissionDeniedError(VFSError):
    """Raised when an operation violates POSIX permissions."""

    def __init__(self, path: str, message: str = "Permission denied"):
        self.path = path
        super().__init__(f"{path}: {message}")


class SymlinkLoopError(VFSError):
    """Raised when resolving symbolic links exceeds maximum depth."""

    def __init__(self, path: str):
        self.path = path
        super().__init__(f"{path}: Too many levels of symbolic links")


class PackageError(ArchOSError):
    """Raised on package manager errors."""


class ShellSyntaxError(ArchOSError):
    """Raised on shell lexing/parsing syntax errors."""

    exit_code = 2


class ShellExit(Exception):
    """Control flow exception raised by `exit` builtin or shutdown."""

    def __init__(self, code: int = 0, shutdown: bool = False, reboot: bool = False):
        self.code = code
        self.shutdown = shutdown
        self.reboot = reboot
        super().__init__(f"Shell exit {code}")


class ShellReturn(Exception):
    """Control flow exception for `return` inside shell functions."""

    def __init__(self, code: int = 0):
        self.code = code
        super().__init__(f"Shell return {code}")


class ShellBreak(Exception):
    """Control flow exception for `break` inside shell loops."""

    def __init__(self, levels: int = 1):
        self.levels = levels


class ShellContinue(Exception):
    """Control flow exception for `continue` inside shell loops."""

    def __init__(self, levels: int = 1):
        self.levels = levels
