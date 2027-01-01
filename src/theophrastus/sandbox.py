"""Runs engines on untrusted code in disposable containers.

The workspace travels in over stdin and the results travel out over stdout. No host path is mounted,
so any Docker daemon works, including a rootless or remote one.
"""

import asyncio
import io
import tarfile
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from theophrastus.settings import Settings

# Everything a script writes to /tmp/out is returned to the caller.
_ENTRYPOINT = """
mkdir /tmp/out
tar --extract
timeout --kill-after 5 "$1" sh -c "$2" > /tmp/out/stdout 2> /tmp/out/stderr
echo $? > /tmp/out/status
tar --create --directory /tmp/out .
"""
_ISOLATION = (
    "--rm",
    "--interactive",
    "--pull=never",
    "--network=none",
    "--read-only",
    "--cap-drop=ALL",
    "--security-opt=no-new-privileges",
    "--pids-limit=512",
    "--log-driver=none",
    "--tmpfs=/work:rw,exec,nosuid,nodev,mode=1777,size=2g",
    "--tmpfs=/tmp:rw,exec,nosuid,nodev,mode=1777,size=2g",
    "--env=HOME=/tmp",
)
# Some engines only exist for x86-64. Docker emulates it on other processors.
_PLATFORM = "--platform=linux/amd64"
_MAX_OUTPUT = 256 * 1024 * 1024
_STARTUP_ALLOWANCE = 60
_TIMED_OUT, _KILLED = 124, 137


class SandboxError(Exception):
    """The container could not run or did not return a usable result."""


@dataclass(frozen=True)
class Execution:
    status: int
    files: dict[str, str]
    seconds: float
    timed_out: bool

    @property
    def stdout(self) -> str:
        return self.files["stdout"]

    @property
    def stderr(self) -> str:
        return self.files["stderr"]


class Sandbox:
    def __init__(self, settings: Settings) -> None:
        self._limits = [
            f"--memory={settings.sandbox_memory}",
            f"--memory-swap={settings.sandbox_memory}",
            f"--cpus={settings.sandbox_cpus}",
        ]
        if settings.sandbox_runtime:
            self._limits.append(f"--runtime={settings.sandbox_runtime}")
        self._slots = asyncio.Semaphore(settings.sandbox_concurrency)

    async def run(
        self, image: str, files: Mapping[str, str], script: str, seconds: int
    ) -> Execution:
        """Runs `script` in a directory holding `files`, for at most `seconds`."""
        name = f"theophrastus-{uuid4().hex[:12]}"
        arguments = [_PLATFORM, *_ISOLATION, *self._limits, f"--name={name}", image]
        entrypoint = ["sh", "-c", _ENTRYPOINT, "sh", str(seconds), script]
        async with self._slots:
            started = time.monotonic()
            process = await _start("run", *arguments, *entrypoint)
            try:
                async with asyncio.timeout(seconds + _STARTUP_ALLOWANCE):
                    output, errors = await _exchange(process, _pack(files))
            except TimeoutError as error:
                raise SandboxError("The container did not stop in time.") from error
            finally:
                # The container may not exist yet, so one attempt is not always enough.
                while process.returncode is None:
                    await _docker("kill", name)
                    await asyncio.wait([asyncio.ensure_future(process.wait())], timeout=1)
            elapsed = time.monotonic() - started
        if process.returncode:
            raise SandboxError(errors.decode(errors="replace").strip() or "The container failed.")
        results = _unpack(output)
        status = int(results.pop("status"))
        # `timeout` says when it ended the script. Out of memory also kills, but sooner.
        timed_out = status == _TIMED_OUT or (status == _KILLED and elapsed >= seconds)
        return Execution(status, results, elapsed, timed_out)

    async def image_id(self, image: str) -> str:
        """Returns the content digest of a local image, or an empty string if it is missing."""
        status, output = await _docker("image", "inspect", "--format={{.Id}}", image)
        if status == 0:
            return output.strip()
        if (await _docker("version"))[0]:
            raise SandboxError("Docker is not running.")
        return ""

    async def build(self, image: str, context: Path) -> None:
        status, output = await _docker("build", _PLATFORM, "--tag", image, str(context))
        if status:
            raise SandboxError(output)


async def _start(*arguments: str) -> asyncio.subprocess.Process:
    pipe = asyncio.subprocess.PIPE
    try:
        return await asyncio.create_subprocess_exec(
            "docker", *arguments, stdin=pipe, stdout=pipe, stderr=pipe
        )
    except FileNotFoundError as error:
        raise SandboxError("Docker is not installed.") from error


async def _docker(*arguments: str) -> tuple[int, str]:
    process = await _start(*arguments)
    output, errors = await process.communicate()
    return process.returncode or 0, (output + errors).decode(errors="replace")


async def _exchange(process: asyncio.subprocess.Process, data: bytes) -> tuple[bytes, bytes]:
    """Feeds stdin while collecting stdout and stderr, refusing unreasonable amounts of output."""
    stdin, stdout, stderr = process.stdin, process.stdout, process.stderr
    if stdin is None or stdout is None or stderr is None:
        raise SandboxError("The container has no standard streams.")

    async def feed() -> None:
        try:
            stdin.write(data)
            await stdin.drain()
        except ConnectionError:
            pass  # The container stopped early. Its exit status explains why.
        finally:
            stdin.close()

    async def collect(stream: asyncio.StreamReader) -> bytes:
        collected = bytearray()
        while chunk := await stream.read(1 << 16):
            collected += chunk
            if len(collected) > _MAX_OUTPUT:
                raise SandboxError("The engine produced too much output.")
        return bytes(collected)

    _, output, errors = await asyncio.gather(feed(), collect(stdout), collect(stderr))
    await process.wait()
    return output, errors


def _pack(files: Mapping[str, str]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for path, text in files.items():
            data = text.encode(errors="surrogateescape")
            entry = tarfile.TarInfo(path)
            entry.size = len(data)
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(data))
    return buffer.getvalue()


def _unpack(data: bytes) -> dict[str, str]:
    files: dict[str, str] = {}
    try:
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for entry in archive:
                stream = archive.extractfile(entry)
                if stream is not None:
                    path = entry.name.removeprefix("./")
                    files[path] = stream.read().decode(errors="replace")
    except tarfile.TarError as error:
        raise SandboxError("The container returned no result.") from error
    if not {"stdout", "stderr", "status"} <= files.keys():
        raise SandboxError("The container returned an incomplete result.")
    return files
