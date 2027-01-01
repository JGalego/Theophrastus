import io
import tarfile
import zipfile

import httpx
import pytest

from theophrastus.sources import SourceError, SourceTree, collect, fetch_github


def tarball(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, data in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return buffer.getvalue()


def zipped(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return buffer.getvalue()


FILES = {"project/src/a.c": b"int a;", "project/README.md": b"# A"}


@pytest.mark.parametrize(("name", "pack"), [("a.tar.gz", tarball), ("a.zip", zipped)])
def test_expands_archives_and_strips_the_common_root(name: str, pack: type) -> None:
    assert dict(collect([(name, pack(FILES))])) == {"README.md": "# A", "src/a.c": "int a;"}


def test_keeps_the_paths_of_files_that_were_not_archived() -> None:
    assert list(collect([("src/a.c", b"int a;"), ("src/b.c", b"int b;")])) == ["src/a.c", "src/b.c"]


def test_leaves_an_archive_among_other_files_closed() -> None:
    fixture = zipped({"src/a.c": b"int other;"})
    tree = collect([("src/a.c", b"int a;"), ("tests/fixture.zip", fixture)])
    assert dict(tree) == {"src/a.c": "int a;"}


@pytest.mark.parametrize(("name", "pack"), [("a.tar.gz", tarball), ("a.zip", zipped)])
def test_counts_only_what_it_keeps_towards_the_limit(
    name: str, pack: type, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("theophrastus.sources.MAX_BYTES", 16)
    skipped = {"node_modules/big.js": b"x" * 64, "logo.png": b"\0" * 64}
    tree = collect([(name, pack({**skipped, "src/a.c": b"int a;", "b.c": b"int b;"}))])
    assert dict(tree) == {"b.c": "int b;", "src/a.c": "int a;"}
    with pytest.raises(SourceError, match="exceed"):
        collect([(name, pack({"a.c": b"x" * 12, "b.c": b"int b;"}))])


def test_leaves_out_credentials_dependencies_and_binaries() -> None:
    tree = collect(
        [
            ("README.md", b"# A"),
            ("src/a.c", b"int a;"),
            (".env", b"TOKEN=1"),
            ("deploy/server.pem", b"key"),
            (".ssh/config", b"Host a"),
            ("node_modules/x/index.js", b"x"),
            (".git/config", b"[core]"),
            ("src/a.o", b"\x7fELF\0\0"),
        ]
    )
    assert list(tree) == ["README.md", "src/a.c"]


def test_leaves_out_specifications_listed_in_the_manifest() -> None:
    manifest = b'[[property]]\nspecification = "verification/a.c"\n'
    files = [("a.c", b"1"), ("theophrastus.toml", manifest), ("verification/a.c", b"2")]
    assert list(collect(files)) == ["a.c", "theophrastus.toml"]


@pytest.mark.parametrize("path", ["../a.c", "/etc/passwd", "a/../../b.c", "..\\a.c"])
def test_rejects_paths_that_escape(path: str) -> None:
    with pytest.raises(SourceError, match="Unsafe path"):
        collect([(path, b"")])


def test_rejects_an_unreadable_archive() -> None:
    with pytest.raises(SourceError, match="cannot be read"):
        collect([("a.zip", b"not a zip")])


def test_rejects_an_empty_submission() -> None:
    with pytest.raises(SourceError, match="no usable files"):
        collect([])


def test_digest_depends_on_paths_and_contents_but_not_on_order() -> None:
    tree = SourceTree({"a": "1", "b": "2"})
    assert tree.digest == SourceTree({"b": "2", "a": "1"}).digest
    assert tree.digest != SourceTree({"a": "12", "b": ""}).digest


@pytest.mark.anyio
async def test_records_the_commit_a_github_download_came_from() -> None:
    archive = tarball({"owner-name-abc1234/src/a.c": b"int a;"})

    def reply(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://api.github.com/repos/owner/name/tarball/main"
        return httpx.Response(200, content=archive)

    async with httpx.AsyncClient(transport=httpx.MockTransport(reply)) as client:
        tree, origin = await fetch_github("https://github.com/owner/name/tree/main", client)
    assert dict(tree) == {"src/a.c": "int a;"}
    assert origin == "https://github.com/owner/name@abc1234"


@pytest.mark.anyio
async def test_rejects_a_download_that_is_no_archive() -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=b"not a tarball"))
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(SourceError, match="cannot be read"):
            await fetch_github("https://github.com/owner/name", client)


@pytest.mark.anyio
async def test_only_downloads_from_github() -> None:
    async with httpx.AsyncClient() as client:
        with pytest.raises(SourceError, match="addresses are supported"):
            await fetch_github("https://example.com/owner/name", client)
