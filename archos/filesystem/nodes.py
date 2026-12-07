"""Virtual filesystem inode/node definitions."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable


class NodeType(str, Enum):
    FILE = "file"
    DIR = "dir"
    SYMLINK = "symlink"
    CHARDEV = "chardev"
    BLKDEV = "blkdev"


@dataclass
class VNode:
    """Represents an inode in the ArchOS virtual filesystem."""

    inode: int
    node_type: NodeType
    mode: int
    uid: int = 0
    gid: int = 0
    content: str = ""
    dynamic_reader: Callable[[], str] | None = None
    dynamic_writer: Callable[[str], None] | None = None
    target: str = ""
    children: dict[str, VNode] = field(default_factory=dict)
    major: int = 0
    minor: int = 0
    atime: float = field(default_factory=time.time)
    mtime: float = field(default_factory=time.time)
    ctime: float = field(default_factory=time.time)
    nlink: int = 1
    fixed_size: int | None = None

    @property
    def is_dir(self) -> bool:
        return self.node_type == NodeType.DIR

    @property
    def is_file(self) -> bool:
        return self.node_type == NodeType.FILE

    @property
    def is_symlink(self) -> bool:
        return self.node_type == NodeType.SYMLINK

    @property
    def size(self) -> int:
        if self.fixed_size is not None:
            return self.fixed_size
        if self.node_type == NodeType.DIR:
            return 4096
        if self.node_type == NodeType.SYMLINK:
            return len(self.target.encode("utf-8"))
        if self.dynamic_reader is not None:
            return len(self.dynamic_reader().encode("utf-8"))
        return len(self.content.encode("utf-8"))

    def read_text(self) -> str:
        self.atime = time.time()
        if self.dynamic_reader is not None:
            return self.dynamic_reader()
        return self.content

    def write_text(self, data: str) -> None:
        now = time.time()
        self.mtime = now
        self.ctime = now
        if self.dynamic_writer is not None:
            self.dynamic_writer(data)
            return
        self.content = data

    def clone_subtree(self, inode_allocator: Callable[[], int]) -> VNode:
        """Deep clone a node (and children if dir) for snapshots/copying."""
        cloned = VNode(
            inode=inode_allocator(),
            node_type=self.node_type,
            mode=self.mode,
            uid=self.uid,
            gid=self.gid,
            content=self.content,
            dynamic_reader=self.dynamic_reader,
            dynamic_writer=self.dynamic_writer,
            target=self.target,
            major=self.major,
            minor=self.minor,
            atime=self.atime,
            mtime=self.mtime,
            ctime=self.ctime,
            nlink=self.nlink,
            fixed_size=self.fixed_size,
        )
        if self.is_dir:
            cloned.children = {
                name: child.clone_subtree(inode_allocator)
                for name, child in self.children.items()
            }
        return cloned
