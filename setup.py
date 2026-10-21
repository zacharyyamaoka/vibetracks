"""The one build step pyproject.toml can't say: ship the contracts inside the wheel (PEP 0011 §8).

``schemas/*.schema.json`` sit at the top of the repo, where PEP 0011 and every producer's repo point; an installed
``vt check`` / ``vt state`` finds them as ``vibetracks/core/schemas/`` (``vibetracks/core/schema.py: schema_dir``).
WHY a copy at build time and not a second committed copy or a symlink: one file per contract, so they can't drift,
and a Windows checkout has no symlinks. MANIFEST.in puts them in the sdist, so a wheel built from it gets them too.
Everything else is declared in pyproject.toml.
"""

from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

SCHEMAS = Path(__file__).resolve().parent / "schemas"


class BuildPyWithSchemas(build_py):
    def run(self) -> None:
        super().run()
        sources = sorted(SCHEMAS.glob("*.schema.json"))
        if not sources:
            raise SystemExit(f"setup.py: no schemas/*.schema.json under {SCHEMAS}: the wheel would have no contracts")
        target = Path(self.build_lib) / "vibetracks" / "core" / "schemas"
        self.mkpath(str(target))
        for source in sources:
            self.copy_file(str(source), str(target / source.name))


setup(cmdclass={"build_py": BuildPyWithSchemas})
