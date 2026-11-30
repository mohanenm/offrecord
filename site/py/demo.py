"""Glue for the website's "Try it" box.

Runs the real `offrecord redact` command inside the browser (Pyodide), on files in Pyodide's
in-memory filesystem, and hands back what the terminal would show. Nothing is written anywhere
else, and the files are removed after each run.
"""

import contextlib
import io
import json
import os
import tempfile

os.environ["RAPIDFUZZ_IMPLEMENTATION"] = "python"  # the compiled extension is not available here

from offrecord import cli

WORK = tempfile.mkdtemp(prefix="offrecord-demo-")  # owner-only, in memory in the browser


def _write(path: str, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)


def redact(text: str, options: str) -> str:
    opts = json.loads(options)
    src = os.path.join(WORK, "transcript")
    conf = os.path.join(WORK, "config.yaml")
    _write(src, text)
    argv = [
        "redact",
        src,
        "--no-mapping",
        "--tier",
        "0",
        "--compress",
        opts["compress"],
        "--output-format",
        opts["format"],
    ]
    names = [n.strip() for n in opts.get("names", []) if n.strip()]
    if opts.get("confidential") or names:
        config = {
            "protect": "confidential" if opts.get("confidential") else "pii",
            "denylist": [{"name": n} for n in names],
        }
        _write(conf, json.dumps(config))  # JSON is valid YAML
        argv += ["--config", conf]
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(argv)
            except SystemExit as e:  # argparse errors
                code = e.code if isinstance(e.code, int) else 2
    finally:
        for p in (src, conf):
            with contextlib.suppress(FileNotFoundError):
                os.remove(p)
    return json.dumps({"code": code, "out": out.getvalue(), "err": err.getvalue()})
