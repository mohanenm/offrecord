"""Dev tool: rebuild the bundled place list src/offrecord/data/places.txt.gz from GeoNames.

    python scripts/build_places.py GEONAMES          # check the committed file (no writes)
    python scripts/build_places.py GEONAMES --write  # rewrite it

GEONAMES is a directory holding countryInfo.txt, admin1CodesASCII.txt and cities500.zip from
https://download.geonames.org/export/dump/ (CC BY 4.0). The script does not download them.
GeoNames updates its dumps daily without versions, so the files used are pinned by SHA-256
below (downloaded 2026-11-30); a refresh is a reviewed data change that updates the pins.

Selection: country names, first-level division names (name and ASCII name), and city names
(name and ASCII name) with a population of 100,000 or more, or 1,000 or more in the US, the
UK, Canada, Australia, New Zealand and Ireland. ASCII entries of three or more characters
only; entries in capitals (abbreviations such as "USA") are left out on purpose.

Only names the other place rules miss are kept: multi-word names containing an ordinary word
(`is_common`: "Grand Rapids", "Palm Springs"), and single ordinary words that name a country,
a first-level division or a city of 100,000 or more ("Reading", "Mobile"). A single word that
is not ordinary is redacted anyway by the unknown-word rule, so it is dropped. The output is
sorted, lower-cased, one name per line. Names starting with "the" are left out: the rest is
either an ordinary word ("The Valley" reads as a phrase) or already caught by the other rules.
"""

import argparse
import hashlib
import io
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_wordlists import gzip_bytes

from offrecord.redact.wordlists import is_common

SHA256 = {
    "countryInfo.txt": "79f8f59ea01cbb40438bf1856dd6c2ff201f03f8fc72d0530b2646aaf603ef04",
    "admin1CodesASCII.txt": "2e4867f5397acb056ea26377601b57af37cb4c81399770225018e9e439e91ad3",
    "cities500.zip": "8be9c75e183ad1b3f2c1e3664059584a6de642da1a0541704bf00f619910d4af",
}
OUT = Path(__file__).resolve().parent.parent / "src" / "offrecord" / "data" / "places.txt.gz"
ENGLISH_SPEAKING = frozenset({"US", "GB", "CA", "AU", "NZ", "IE"})
TOKEN_RE = re.compile(r"[^\W\d_]+(?:'[^\W\d_]+)?")


def read(src: Path, name: str) -> bytes:
    raw = (src / name).read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != SHA256[name]:
        sys.exit(f"{name}: SHA-256 {digest} is not the pinned file ({SHA256[name]})")
    return raw


def candidates(src: Path) -> dict[str, bool]:
    """Lower-cased name -> whether it is big (a country, a division or a city of 100,000+)."""
    out: dict[str, bool] = {}

    def add(name: str, big: bool) -> None:
        name = name.strip()
        if len(name) < 3 or not name.isascii() or name.isupper():
            return
        key = name.lower()
        out[key] = out.get(key, False) or big

    for line in read(src, "countryInfo.txt").decode("utf-8").splitlines():
        if line and not line.startswith("#"):
            add(line.split("\t")[4], True)
    for line in read(src, "admin1CodesASCII.txt").decode("utf-8").splitlines():
        f = line.split("\t")
        add(f[1], True)
        add(f[2], True)
    with zipfile.ZipFile(io.BytesIO(read(src, "cities500.zip"))) as z:
        text = z.read("cities500.txt").decode("utf-8")
    for line in text.splitlines():
        f = line.split("\t")
        pop = int(f[14] or 0)
        if pop >= 100_000 or (pop >= 1_000 and f[8] in ENGLISH_SPEAKING):
            add(f[1], pop >= 100_000)
            add(f[2], pop >= 100_000)
    return out


def select(names: dict[str, bool]) -> list[str]:
    keep = []
    for name, big in names.items():
        toks = TOKEN_RE.findall(name)
        if toks[:1] == ["the"]:
            continue  # "The Valley": an ordinary phrase at the start of a sentence
        several = len(toks) > 1 and any(is_common(t) for t in toks)
        if several or (big and is_common(toks[0])):
            keep.append(name)
    return sorted(keep)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("geonames", type=Path, help="directory with the three GeoNames files")
    ap.add_argument("--write", action="store_true", help="rewrite src/offrecord/data/places.txt.gz")
    args = ap.parse_args()
    names = select(candidates(args.geonames))
    built = gzip_bytes(names)
    if args.write:
        OUT.write_bytes(built)
        print(f"{OUT.name}: wrote {len(names)} entries")
        return 0
    if built == OUT.read_bytes():
        print(f"{OUT.name}: identical ({len(names)} entries)")
        return 0
    print(f"{OUT.name}: differs from a rebuild ({len(names)} entries rebuilt)")
    return 1


if __name__ == "__main__":
    sys.exit(main())
