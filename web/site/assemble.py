# /// script
# requires-python = "==3.14.*"
# dependencies = ["pyodide-build==0.39.4"]
# ///
"""Packs Theophrastus for Pyodide, the Python that runs in the browser.

Every version and hash comes from `uv.lock`. Parsers are published without a wheel for WebAssembly,
so they are compiled here. The result is `public/python/`, which the site serves as it is, next to
a package index in `public/simple/` for the installers.
"""

import hashlib
import json
import shutil
import subprocess
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile
from collections.abc import Iterator
from pathlib import Path

SITE = Path(__file__).parent
ROOT = SITE.parent.parent
PYODIDE = SITE.parent / "node_modules/pyodide"
CACHE = SITE / ".cache"
OUTPUT = SITE / "public/python"
INDEX = SITE / "public/simple/theophrastus"
IMPORTED = ["httpx", "pydantic-settings", "tree-sitter", "tree-sitter-systemverilog"]
RUNTIME = ["pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"]
PLATFORMS = ("-none-any.whl", "-cp314-cp314-pyemscripten_2026_0_wasm32.whl")


def main() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())
    packages = {package["name"]: package for package in lock["package"]}
    CACHE.mkdir(exist_ok=True)
    wheels = [wheel_of(packages[name]) for name in sorted(closure(packages, IMPORTED))]
    shutil.rmtree(OUTPUT, ignore_errors=True)
    OUTPUT.mkdir(parents=True)
    own = own_wheel()
    pack([*wheels, own], OUTPUT / "packages.zip")
    publish(own)
    for name in RUNTIME:
        shutil.copy(PYODIDE / name, OUTPUT)


def closure(packages: dict[str, dict], names: list[str]) -> set[str]:
    found: set[str] = set()
    while names:
        name = names.pop()
        if name not in found:
            found.add(name)
            names += [entry["name"] for entry in packages[name].get("dependencies", [])]
    return found


def wheel_of(package: dict) -> Path:
    for wheel in package.get("wheels", []):
        if wheel["url"].endswith(PLATFORMS):
            return download(wheel)
    return compiled(download(package["sdist"]))


def download(file: dict) -> Path:
    path = CACHE / file["url"].rsplit("/", 1)[1]
    if not path.exists():
        with urllib.request.urlopen(file["url"]) as reply:
            path.write_bytes(reply.read())
    if f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}" != file["hash"]:
        raise SystemExit(f"{path} does not match its hash in uv.lock.")
    return path


def compiled(sdist: Path) -> Path:
    name = sdist.name.removesuffix(".tar.gz")
    output = CACHE / f"{name}-wasm"
    if not output.exists():
        version = json.loads((PYODIDE / "package.json").read_text())["version"]
        run("pyodide", "xbuildenv", "install", version)
        run("pyodide", "xbuildenv", "install-emscripten")
        with tempfile.TemporaryDirectory() as folder, tarfile.open(sdist) as archive:
            archive.extractall(folder, filter="data")
            run("pyodide", "build", Path(folder, name), "--outdir", output)
    return next(output.glob("*.whl"))


def own_wheel() -> Path:
    output = CACHE / "own"
    shutil.rmtree(output, ignore_errors=True)
    run("uv", "build", "--quiet", "--wheel", "--out-dir", output, ROOT)
    return next(output.glob("*.whl"))


def publish(wheel: Path) -> None:
    """Offers the program in the form of a package index, which is where the installers get it."""
    with zipfile.ZipFile(wheel) as archive:
        if "theophrastus/static/index.html" not in archive.namelist():
            raise SystemExit("The package has no web application. Is npm installed?")
    shutil.rmtree(INDEX, ignore_errors=True)
    INDEX.mkdir(parents=True)
    shutil.copy(wheel, INDEX)
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    link = f'<a href="{wheel.name}#sha256={digest}">{wheel.name}</a>'
    (INDEX / "index.html").write_text(f"<!doctype html>\n{link}\n", encoding="utf-8")


def pack(wheels: list[Path], output: Path) -> None:
    """Unpacks all wheels into one archive that depends only on their content."""
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, content in contents(wheels):
            archive.writestr(zipfile.ZipInfo(name), content, zipfile.ZIP_DEFLATED)


def contents(wheels: list[Path]) -> Iterator[tuple[str, bytes]]:
    for wheel in wheels:
        with zipfile.ZipFile(wheel) as archive:
            for name in archive.namelist():
                if not name.startswith("theophrastus/static/"):
                    yield name, archive.read(name)


def run(*command: str | Path) -> None:
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
