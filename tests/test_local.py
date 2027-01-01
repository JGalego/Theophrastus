import subprocess
from pathlib import Path

import pytest

from theophrastus.local import path_within, read_directory
from theophrastus.sources import SourceError


def git(folder: Path, *arguments: str) -> None:
    subprocess.run(["git", *arguments], cwd=folder, check=True, capture_output=True)  # noqa: S603, S607


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "src").mkdir()
    (tmp_path / "src/a.c").write_text("int a;")
    (tmp_path / "build.log").write_text("noise")
    return tmp_path


def test_names_files_by_their_path_in_the_directory(project: Path) -> None:
    assert dict(read_directory(project)) == {"build.log": "noise", "src/a.c": "int a;"}
    assert dict(read_directory(project / "src")) == {"a.c": "int a;"}
    assert path_within(project / "src/a.c", project) == "src/a.c"


def test_leaves_out_what_git_ignores(project: Path) -> None:
    git(project, "init", "--quiet")
    (project / ".gitignore").write_text("*.log\n")
    assert list(read_directory(project)) == [".gitignore", "src/a.c"]


def test_runs_no_program_that_a_repository_names(project: Path) -> None:
    git(project, "init", "--quiet")
    hook = project / "hook.sh"
    hook.write_text(f"#!/bin/sh\ntouch {project / 'ran'}\n")
    hook.chmod(0o755)
    git(project, "config", "core.fsmonitor", str(hook))
    read_directory(project)
    assert not (project / "ran").exists()


def test_stays_inside_the_directory(
    project: Path, tmp_path_factory: pytest.TempPathFactory
) -> None:
    outside = tmp_path_factory.mktemp("outside") / "secret.c"
    outside.write_text("int secret;")
    (project / "src/link.c").symlink_to(outside)
    assert "src/link.c" not in read_directory(project)
    with pytest.raises(SourceError, match="is not inside"):
        path_within(outside, project)
