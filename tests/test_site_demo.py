"""The website's "Try it" box runs the real CLI in the browser, on pure-Python rapidfuzz and
jellyfish (Pyodide has no build of either). Check, in CPython, that the packaged code and the
glue give exactly what the installed CLI gives."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
CALL = (
    "Priya Okonkwo: Thanks for jumping on. Is Tomasz with us?\n"
    "Tomasz Wierzbicki: I'm here, dialling in from the Duluth office.\n"
    "Priya Okonkwo: Great. So the Halvorsen renewal is due on March 14, 2027, at $42,000 a year.\n"
    "Tomasz Wierzbicki: Mm-hmm.\n"
    "Priya Okonkwo: Can you send the draft to tomasz.w@example.com?\n"
    "Tomasz Wierzbicki: Will do. Or call me on four one five five five five oh one four two.\n"
    "Priya Okonkwo: One more thing. Dana is out next week, she's having knee surgery.\n"
    "Tomasz Wierzbicki: Understood. I'll copy Marcus Feld instead.\n"
)
OPTIONS = [
    {"compress": "light", "format": "compact"},
    {"compress": "none", "format": "original", "confidential": True, "names": ["Halvorsen"]},
]


def _norm(text: str) -> str:
    return re.sub(r"<([A-Z]+)[0-9]+>", r"<\1#>", text).strip()


def _cli(path: Path, opts: dict, home: Path, tmp: Path) -> tuple[str, str]:
    argv = [
        sys.executable,
        "-m",
        "offrecord",
        "redact",
        str(path),
        "--no-mapping",
        "--tier",
        "0",
        "--compress",
        opts["compress"],
        "--output-format",
        opts["format"],
    ]
    if opts.get("confidential") or opts.get("names"):
        conf = tmp / "c.yaml"
        conf.write_text(
            json.dumps(
                {"protect": "confidential", "denylist": [{"name": n} for n in opts["names"]]}
            )
        )
        conf.chmod(0o600)
        argv += ["--config", str(conf)]
    env = {**os.environ, "HOME": str(home)}
    r = subprocess.run(argv, capture_output=True, text=True, env=env, check=True)
    return _norm(r.stdout), _norm(r.stderr)


@pytest.mark.parametrize("opts", OPTIONS)
def test_browser_glue_matches_cli(tmp_path: Path, opts: dict) -> None:
    sys.path.insert(0, str(ROOT / "scripts"))
    try:
        import build_site_demo
    finally:
        sys.path.pop(0)
    pkg = tmp_path / "offrecord.zip"
    assert build_site_demo.main(["--out", str(pkg)]) == 0
    unpacked = tmp_path / "site-packages"
    with zipfile.ZipFile(pkg) as z:
        names = z.namelist()
        assert not [n for n in names if n.endswith((".so", ".pyd"))]
        z.extractall(unpacked)
    home = tmp_path / "home"
    home.mkdir()
    src = tmp_path / "call.txt"
    src.write_text(CALL)
    # -I: only the unpacked zip and the glue are importable, as in the browser
    code = (
        "import sys, json; sys.path[:0] = [sys.argv[1], sys.argv[2]]; import demo; "
        "import rapidfuzz.fuzz, jellyfish; "
        "assert rapidfuzz.fuzz.ratio.__module__.endswith('_py'), 'rapidfuzz is not pure Python'; "
        "assert jellyfish.metaphone.__module__ == 'jellyfish._jellyfish'; "
        "print(demo.redact(open(sys.argv[3]).read(), sys.argv[4]))"
    )
    r = subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            code,
            str(unpacked),
            str(ROOT / "site" / "py"),
            str(src),
            json.dumps(opts),
        ],
        capture_output=True,
        text=True,
        env={**os.environ, "HOME": str(home)},
        check=True,
    )
    got = json.loads(r.stdout)
    assert got["code"] == 0
    assert (_norm(got["out"]), _norm(got["err"])) == _cli(src, opts, home, tmp_path)
