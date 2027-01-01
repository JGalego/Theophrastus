"""Turns uploads, archives and GitHub repositories into an immutable in-memory source tree.

Nothing is ever extracted to the host filesystem.
"""

import hashlib
import io
import itertools
import re
import tarfile
import tomllib
import zipfile
from collections.abc import Iterable, Iterator, Mapping
from pathlib import PurePosixPath
from typing import IO

import httpx

from theophrastus.domain import readable

MANIFEST = "theophrastus.toml"
_ARCHIVES = (".tar", ".tar.gz", ".tgz", ".zip")
_IGNORED = {".git", ".hg", ".svn", ".venv", "__pycache__", "node_modules", "target"}
_IGNORED |= {".aws", ".gnupg", ".kube", ".ssh"}
_CREDENTIALS = re.compile(
    r"\.env(?:\..+)?|\.netrc|\.npmrc|\.pypirc|\.git-credentials|credentials(?:\.json)?|"
    r"id_(?:rsa|dsa|ecdsa|ed25519)|.+\.(?:pem|key|p12|pfx|keystore|jks|kdbx)",
    re.IGNORECASE,
)
_GITHUB = re.compile(
    r"https://github\.com/(?P<owner>[\w.-]+)/(?P<name>[\w.-]+?)(?:\.git)?"
    r"(?:/tree/(?P<ref>[\w./-]+))?/?"
)
_TIMEOUT = 60
_SNIFFED = 8192
MAX_FILES = 20_000
MAX_BYTES = 64 * 1024 * 1024


class SourceError(Exception):
    """The submitted sources cannot be used."""


class SourceTree(Mapping[str, str]):
    """Relative POSIX paths mapped to file contents."""

    def __init__(self, files: Mapping[str, str]) -> None:
        self._files = dict(sorted(files.items()))
        digest = hashlib.sha256()
        for path, text in self._files.items():
            for part in (path, text):
                data = part.encode(errors="surrogateescape")
                digest.update(len(data).to_bytes(8))
                digest.update(data)
        self.digest = digest.hexdigest()

    def __getitem__(self, path: str) -> str:
        return self._files[path]

    def __iter__(self) -> Iterator[str]:
        return iter(self._files)

    def __len__(self) -> int:
        return len(self._files)


def collect(uploads: Iterable[tuple[str, bytes]]) -> SourceTree:
    """Builds a tree from named files, or from the files of an archive that is submitted alone.

    An archive among other files is one of the project's files, so it stays closed. The folder
    that wraps everything in an archive is dropped from the paths. Credentials, version control
    data, dependencies and binary files are left out.
    """
    rest = iter(uploads)
    first = list(itertools.islice(rest, 2))
    archived = len(first) == 1 and first[0][0].endswith(_ARCHIVES)
    files: dict[str, str] = {}
    total = 0
    for name, data in _unpack(*first[0]) if archived else itertools.chain(first, rest):
        path = relative(name)
        if path is None or b"\0" in data[:_SNIFFED]:
            continue
        total += len(data)
        files[path] = data.decode(errors="surrogateescape")
        if len(files) > MAX_FILES or total > MAX_BYTES:
            raise SourceError(
                f"The sources exceed {MAX_FILES} files or {MAX_BYTES // 1024**2} MiB."
            )
    if not files:
        raise SourceError("The submission contains no usable files.")
    if archived:
        files = _without_common_root(files)
    return SourceTree(_without_specifications(files))


async def fetch_github(url: str, client: httpx.AsyncClient) -> tuple[SourceTree, str]:
    """Downloads a repository and returns its tree with the exact origin, including the commit."""
    match = _GITHUB.fullmatch(url.strip())
    if match is None:
        raise SourceError("Only https://github.com/OWNER/NAME addresses are supported.")
    repository = f"{match['owner']}/{match['name']}"
    address = f"https://api.github.com/repos/{repository}/tarball/{match['ref'] or ''}"
    data = bytearray()
    try:
        async with client.stream("GET", address, follow_redirects=True, timeout=_TIMEOUT) as reply:
            reply.raise_for_status()
            async for chunk in reply.aiter_bytes():
                data += chunk
                if len(data) > MAX_BYTES:
                    raise SourceError(f"The repository exceeds {MAX_BYTES // 1024**2} MiB.")
    except httpx.HTTPError as error:
        raise SourceError(f"GitHub did not return {repository}: {error}") from error
    try:
        with _opened(bytes(data)) as archive:
            root = next(iter(archive)).name.split("/")[0]
    except (tarfile.TarError, EOFError, StopIteration) as error:
        raise SourceError(
            f"GitHub returned an archive of {repository} that cannot be read."
        ) from error
    commit = root.rsplit("-", 1)[-1]
    return collect(
        [("repository.tar.gz", bytes(data))]
    ), f"https://github.com/{repository}@{commit}"


def _unpack(name: str, data: bytes) -> Iterator[tuple[str, bytes]]:
    return _unzip(data) if name.endswith(".zip") else _untar(data)


def _unzip(data: bytes) -> Iterator[tuple[str, bytes]]:
    remaining = MAX_BYTES
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for entry in archive.infolist():
                if entry.is_dir() or relative(entry.filename) is None:
                    continue
                with archive.open(entry) as stream:
                    content = _text(stream, remaining)
                if content is not None:
                    remaining -= len(content)
                    yield entry.filename, content
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError) as error:
        raise SourceError("The zip archive cannot be read.") from error


def _untar(data: bytes) -> Iterator[tuple[str, bytes]]:
    remaining = MAX_BYTES
    try:
        with _opened(data) as archive:
            for entry in archive:
                stream = archive.extractfile(entry) if entry.isreg() else None
                if stream is None or relative(entry.name) is None:
                    continue
                content = _text(stream, remaining)
                if content is not None:
                    remaining -= len(content)
                    yield entry.name, content
    except (tarfile.TarError, EOFError, OSError) as error:
        raise SourceError("The tar archive cannot be read.") from error


def _text(stream: IO[bytes], limit: int) -> bytes | None:
    """Reads a file up to one byte past the limit, which `collect` then reports. Reads no more
    than the start of a binary file, so that only what is kept counts towards the limit."""
    start = stream.read(_SNIFFED)
    if b"\0" in start:
        return None
    return start + stream.read(max(limit + 1 - len(start), 0))


def _opened(data: bytes) -> tarfile.TarFile:
    return tarfile.open(fileobj=io.BytesIO(data), mode="r:*")


def relative(name: str) -> str | None:
    """Normalises a path, rejecting escapes and dropping files that must not be submitted."""
    path = PurePosixPath(readable(name).replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise SourceError(f"Unsafe path: {name}")
    if _IGNORED.intersection(path.parts[:-1]) or _CREDENTIALS.fullmatch(path.name):
        return None
    return str(path)


def _without_common_root(files: dict[str, str]) -> dict[str, str]:
    roots = {path.split("/", 1)[0] for path in files}
    if len(roots) != 1 or any("/" not in path for path in files):
        return files
    return {path.split("/", 1)[1]: text for path, text in files.items()}


def _without_specifications(files: dict[str, str]) -> dict[str, str]:
    """Drops the specifications a manifest refers to. They describe the project's code."""
    try:
        entries = tomllib.loads(files.get(MANIFEST, "")).get("property", [])
        listed = {entry.get("specification") for entry in entries}
    except (tomllib.TOMLDecodeError, AttributeError):
        return files
    return {path: text for path, text in files.items() if path not in listed}
