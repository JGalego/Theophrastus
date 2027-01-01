"""Builds the web application into the package, which needs npm."""

import shutil
import subprocess
from pathlib import Path
from typing import Any

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class InterfaceHook(BuildHookInterface[Any]):
    def initialize(self, version: str, build_data: dict[str, Any]) -> None:  # noqa: ARG002
        root = Path(self.root)
        if version == "editable":
            return
        npm = shutil.which("npm")
        if npm is None or not (root / "web/app").exists():
            # An image or a source archive brings the application already built.
            if not (root / "src/theophrastus/static/index.html").exists():
                self.app.display_warning("Without npm, the package has no web application.")
            return
        if not (root / "web/node_modules").exists():
            self._run(npm, "ci", "--workspace", "app")
        self._run(npm, "exec", "--", "vite", "build", "app")

    def _run(self, *command: str) -> None:
        subprocess.run(command, cwd=Path(self.root, "web"), check=True)  # noqa: S603
