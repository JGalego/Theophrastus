"""Reads a project from the local file system."""

import subprocess
from pathlib import Path

from theophrastus.sources import SourceError, SourceTree, collect, relative


def read_directory(path: Path) -> SourceTree:
    """Reads a file or directory. In a Git repository, ignored files are left out."""
    if not path.exists():
        raise SourceError(f"{path} does not exist.")
    if path.is_file():
        return collect([(path.name, path.read_bytes())])
    files = _tracked(path) or [file for file in path.rglob("*") if file.is_file()]
    root = path.resolve()
    names = ((file, file.relative_to(path).as_posix()) for file in files)
    named = (
        (name, file.read_bytes())
        for file, name in names
        if file.is_file() and file.resolve().is_relative_to(root) and relative(name) is not None
    )
    return collect(named)


def path_within(file: Path, root: Path) -> str:
    """Returns the name a file has in the tree that `read_directory` builds from `root`."""
    try:
        return file.resolve().relative_to(root.resolve()).as_posix()
    except ValueError as error:
        raise SourceError(f"{file} is not inside {root.resolve()}.") from error


def _tracked(path: Path) -> list[Path]:
    """Asks Git for tracked and new files. Returns nothing outside a repository."""
    # A repository can name a program for Git to run, and this one may not be the user's own.
    command = ["git", "-c", "core.fsmonitor=false", "ls-files", "-z"]
    command += ["--cached", "--others", "--exclude-standard"]
    try:
        listing = subprocess.run(command, cwd=path, capture_output=True, check=True)  # noqa: S603
    except (OSError, subprocess.CalledProcessError):
        return []
    return [path / name for name in listing.stdout.decode().split("\0") if name]
