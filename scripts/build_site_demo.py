"""Build site/py/offrecord.zip: the Python the website's "Try it" box runs in the browser.

The zip holds the offrecord package from src/, plus the pure-Python parts of rapidfuzz and
jellyfish (Pyodide has no build of either; both ship pure-Python implementations). It is
unpacked into Pyodide's site-packages. PyYAML and cryptography come from Pyodide itself
(site/py/pyodide/).

Run from the repository root, in an environment where offrecord's dependencies are installed:

    python scripts/build_site_demo.py [--out PATH]

The Pages workflow runs this before publishing, so the demo always matches the code on main.
"""

from __future__ import annotations

import importlib.util
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "py" / "offrecord.zip"
SHIM = (
    '"""Pure-Python jellyfish for the browser demo: the Rust extension does not run there."""\n'
    "from ._jellyfish import *  # noqa: F401,F403\n"
)
SKIP_DIRS = {"__pycache__", "__pyinstaller"}


def _package_dir(name: str) -> Path:
    spec = importlib.util.find_spec(name)
    if spec is None or not spec.submodule_search_locations:
        sys.exit(f"build_site_demo: {name} is not installed")
    return Path(next(iter(spec.submodule_search_locations)))


def _licence(name: str) -> tuple[str, bytes] | None:
    from importlib.metadata import distribution

    dist = distribution(name)
    for f in dist.files or ():
        if "licen" in f.name.lower() or f.name.lower() in {"copying", "notice"}:
            return f"licences/{name}-{f.name}", Path(str(dist.locate_file(f))).read_bytes()
    return None


def _add_tree(z: zipfile.ZipFile, src: Path, arc_root: str, *, python_only: bool) -> int:
    n = 0
    for p in sorted(src.rglob("*")):
        if not p.is_file() or SKIP_DIRS & set(p.relative_to(src).parts):
            continue
        if p.suffix in {".so", ".pyd", ".pyc"} or (
            python_only and p.suffix not in {".py", ".typed"}
        ):
            continue
        z.write(p, f"{arc_root}/{p.relative_to(src).as_posix()}")
        n += 1
    return n


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[1]) if args[:1] == ["--out"] and len(args) == 2 else OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        n = _add_tree(z, ROOT / "src" / "offrecord", "offrecord", python_only=False)
        n += _add_tree(z, _package_dir("rapidfuzz"), "rapidfuzz", python_only=True)
        jf = _package_dir("jellyfish")
        z.write(jf / "_jellyfish.py", "jellyfish/_jellyfish.py")
        z.writestr("jellyfish/__init__.py", SHIM)
        n += 2
        for dist in ("rapidfuzz", "jellyfish"):
            lic = _licence(dist)
            if lic is None:
                sys.exit(f"build_site_demo: no licence file found for {dist}")
            z.writestr(*lic)
    tmp.replace(out)
    print(f"build_site_demo: {n} files, {out.stat().st_size // 1024} KB -> {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
