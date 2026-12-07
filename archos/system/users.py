"""User, group, password, and sudoers management backed by /etc/passwd, /etc/group, /etc/shadow."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from archos.filesystem.virtual_fs import VirtualFileSystem


def _hash_password(password: str) -> str:
    digest = hashlib.sha256(password.encode("utf-8")).hexdigest()[:24]
    return f"$6$archos${digest}"


@dataclass
class UserAccount:
    username: str
    uid: int
    gid: int
    gecos: str
    home: str
    shell: str
    password_hash: str


@dataclass
class GroupRecord:
    name: str
    gid: int
    members: list[str] = field(default_factory=list)


class UserManager:
    """Manages simulated Linux users, groups, and authentication databases."""

    def __init__(self, vfs: VirtualFileSystem) -> None:
        self.vfs = vfs
        self.users: dict[str, UserAccount] = {}
        self.groups: dict[str, GroupRecord] = {}
        self.current_username: str = "user"
        self._init_defaults()

    def _init_defaults(self) -> None:
        self.groups = {
            "root": GroupRecord("root", 0, ["root"]),
            "wheel": GroupRecord("wheel", 10, ["user"]),
            "audio": GroupRecord("audio", 92, ["user"]),
            "video": GroupRecord("video", 91, ["user"]),
            "storage": GroupRecord("storage", 95, ["user"]),
            "users": GroupRecord("users", 100, ["user"]),
            "user": GroupRecord("user", 1000, []),
        }
        self.users = {
            "root": UserAccount(
                username="root",
                uid=0,
                gid=0,
                gecos="root",
                home="/root",
                shell="/bin/bash",
                password_hash=_hash_password("root"),
            ),
            "user": UserAccount(
                username="user",
                uid=1000,
                gid=1000,
                gecos="ArchOS User",
                home="/home/user",
                shell="/bin/bash",
                password_hash=_hash_password("user"),
            ),
        }
        self.sync_etc_files()
        self.vfs.write_file(
            "/etc/sudoers",
            (
                "# /etc/sudoers - ArchOS privilege escalation policy\n"
                "Defaults env_reset\n"
                "root ALL=(ALL:ALL) ALL\n"
                "%wheel ALL=(ALL:ALL) NOPASSWD: ALL\n"
            ),
            mode=0o440,
            uid=0,
            gid=0,
            bypass_perm=True,
        )

    def sync_etc_files(self) -> None:
        """Write /etc/passwd, /etc/group, and /etc/shadow in VFS."""
        passwd_lines = []
        shadow_lines = []
        for u in sorted(self.users.values(), key=lambda x: x.uid):
            passwd_lines.append(f"{u.username}:x:{u.uid}:{u.gid}:{u.gecos}:{u.home}:{u.shell}")
            shadow_lines.append(f"{u.username}:{u.password_hash}:19800:0:99999:7:::")

        group_lines = []
        for g in sorted(self.groups.values(), key=lambda x: x.gid):
            group_lines.append(f"{g.name}:x:{g.gid}:{','.join(g.members)}")

        self.vfs.write_file(
            "/etc/passwd", "\n".join(passwd_lines) + "\n", mode=0o644, uid=0, gid=0, bypass_perm=True
        )
        self.vfs.write_file(
            "/etc/group", "\n".join(group_lines) + "\n", mode=0o644, uid=0, gid=0, bypass_perm=True
        )
        self.vfs.write_file(
            "/etc/shadow", "\n".join(shadow_lines) + "\n", mode=0o600, uid=0, gid=0, bypass_perm=True
        )

    @property
    def current_user(self) -> UserAccount:
        return self.users[self.current_username]

    def get_user(self, username: str) -> UserAccount | None:
        return self.users.get(username)

    def get_user_by_uid(self, uid: int) -> UserAccount | None:
        for u in self.users.values():
            if u.uid == uid:
                return u
        return None

    def get_group(self, name: str) -> GroupRecord | None:
        return self.groups.get(name)

    def get_group_by_gid(self, gid: int) -> GroupRecord | None:
        for g in self.groups.values():
            if g.gid == gid:
                return g
        return None

    def uid_to_name(self, uid: int) -> str:
        u = self.get_user_by_uid(uid)
        return u.username if u else str(uid)

    def gid_to_name(self, gid: int) -> str:
        g = self.get_group_by_gid(gid)
        return g.name if g else str(gid)

    def get_user_groups(self, username: str) -> list[GroupRecord]:
        user = self.users.get(username)
        if not user:
            return []
        result: list[GroupRecord] = []
        primary = self.get_group_by_gid(user.gid)
        if primary:
            result.append(primary)
        for g in sorted(self.groups.values(), key=lambda x: x.gid):
            if username in g.members and g not in result:
                result.append(g)
        return result

    def get_user_gids(self, username: str) -> set[int]:
        return {g.gid for g in self.get_user_groups(username)}

    def verify_password(self, username: str, password: str) -> bool:
        user = self.users.get(username)
        if not user:
            return False
        if user.password_hash in ("!", "*", ""):
            return False
        return user.password_hash == _hash_password(password)

    def set_password(self, username: str, new_password: str) -> None:
        if username not in self.users:
            raise KeyError(f"user '{username}' does not exist")
        self.users[username].password_hash = _hash_password(new_password)
        self.sync_etc_files()

    def next_uid(self) -> int:
        used = {u.uid for u in self.users.values() if u.uid >= 1000}
        uid = 1000
        while uid in used:
            uid += 1
        return uid

    def next_gid(self) -> int:
        used = {g.gid for g in self.groups.values() if g.gid >= 1000}
        gid = 1000
        while gid in used:
            gid += 1
        return gid

    def add_group(self, name: str, gid: int | None = None) -> GroupRecord:
        if name in self.groups:
            raise ValueError(f"groupadd: group '{name}' already exists")
        if gid is None:
            gid = self.next_gid()
        elif any(g.gid == gid for g in self.groups.values()):
            raise ValueError(f"groupadd: GID '{gid}' already exists")
        grp = GroupRecord(name=name, gid=gid, members=[])
        self.groups[name] = grp
        self.sync_etc_files()
        return grp

    def add_user(
        self,
        username: str,
        uid: int | None = None,
        gid: int | None = None,
        home: str | None = None,
        shell: str = "/bin/bash",
        gecos: str = "",
        create_home: bool = False,
        extra_groups: list[str] | None = None,
    ) -> UserAccount:
        if username in self.users:
            raise ValueError(f"useradd: user '{username}' already exists")
        if uid is None:
            uid = self.next_uid()
        elif any(u.uid == uid for u in self.users.values()):
            raise ValueError(f"useradd: UID {uid} is not unique")

        if gid is None:
            if username in self.groups:
                gid = self.groups[username].gid
            else:
                grp = self.add_group(username, gid=uid if not any(g.gid == uid for g in self.groups.values()) else None)
                gid = grp.gid
        else:
            if not self.get_group_by_gid(gid):
                raise ValueError(f"useradd: group '{gid}' does not exist")

        home_dir = home or f"/home/{username}"
        acct = UserAccount(
            username=username,
            uid=uid,
            gid=gid,
            gecos=gecos or username,
            home=home_dir,
            shell=shell,
            password_hash="!",
        )
        self.users[username] = acct

        for gname in extra_groups or []:
            if gname not in self.groups:
                raise ValueError(f"useradd: group '{gname}' does not exist")
            if username not in self.groups[gname].members:
                self.groups[gname].members.append(username)

        if create_home:
            self.vfs.makedirs(home_dir, mode=0o755, uid=uid, gid=gid, exist_ok=True, bypass_perm=True)
            self.vfs.chown(home_dir, uid, gid, bypass_perm=True)
            self.vfs.write_file(
                f"{home_dir}/.bashrc",
                "# ~/.bashrc\nalias ll='ls -la'\n",
                mode=0o644,
                uid=uid,
                gid=gid,
                bypass_perm=True,
            )

        self.sync_etc_files()
        return acct

    def delete_user(self, username: str, remove_home: bool = False) -> None:
        if username not in self.users:
            raise ValueError(f"userdel: user '{username}' does not exist")
        if username == "root":
            raise ValueError("userdel: cannot remove root user")
        acct = self.users.pop(username)
        for grp in self.groups.values():
            if username in grp.members:
                grp.members.remove(username)
        if username in self.groups and not self.groups[username].members:
            if not any(u.gid == self.groups[username].gid for u in self.users.values()):
                del self.groups[username]
        if remove_home and self.vfs.exists(acct.home):
            self.vfs.rm_recursive(acct.home, bypass_perm=True)
        self.sync_etc_files()

    def modify_user(
        self,
        username: str,
        new_home: str | None = None,
        new_shell: str | None = None,
        add_groups: list[str] | None = None,
        append_groups: bool = False,
        new_login: str | None = None,
    ) -> None:
        if username not in self.users:
            raise ValueError(f"usermod: user '{username}' does not exist")
        acct = self.users[username]
        if new_home is not None:
            acct.home = new_home
        if new_shell is not None:
            acct.shell = new_shell
        if add_groups is not None:
            for gname in add_groups:
                if gname not in self.groups:
                    raise ValueError(f"usermod: group '{gname}' does not exist")
            if not append_groups:
                for g in self.groups.values():
                    if username in g.members and g.gid != acct.gid:
                        g.members.remove(username)
            for gname in add_groups:
                if username not in self.groups[gname].members:
                    self.groups[gname].members.append(username)
        if new_login and new_login != username:
            if new_login in self.users:
                raise ValueError(f"usermod: user '{new_login}' already exists")
            del self.users[username]
            acct.username = new_login
            self.users[new_login] = acct
            for g in self.groups.values():
                if username in g.members:
                    g.members[g.members.index(username)] = new_login
        self.sync_etc_files()

    def check_sudo(self, username: str) -> tuple[bool, bool]:
        """Return (is_allowed, requires_password) by parsing /etc/sudoers."""
        if username == "root":
            return True, False
        try:
            content = self.vfs.read_file("/etc/sudoers", bypass_perm=True)
        except Exception:
            content = ""
        user_groups = {g.name for g in self.get_user_groups(username)}
        allowed = False
        nopasswd = False
        for raw in content.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or line.startswith("Defaults"):
                continue
            parts = line.split()
            if not parts:
                continue
            subject = parts[0]
            matched = (subject == username) or (subject.startswith("%") and subject[1:] in user_groups)
            if matched:
                allowed = True
                if "NOPASSWD:" in line:
                    nopasswd = True
        return allowed, not nopasswd
