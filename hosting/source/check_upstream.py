#!/usr/bin/env python3
"""Checks the upstream files of the recipes without running them, and notes the results in checks.csv.

    check_upstream.py [package...]     every package that has no result yet when no name is given

For each file: the SHA-256 of the recipe, the checksum published by the author when there is one,
and an antivirus scan with ClamAV (apt install clamav, then freshclam). A detected file is an error:
remove the package. "partial" means that the antivirus reached its limits before the end of the file:
remove the package too, the tests refuse it. No detection does not prove that a program is harmless.
"""
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from csv import DictReader, DictWriter
from datetime import date
from hashlib import new as new_hash
from os.path import join
from pathlib import Path
from re import match, search
from subprocess import PIPE, run
from tempfile import TemporaryDirectory
from urllib.error import URLError
from urllib.request import Request, urlopen

from wcrsource import HERE, SourceError, fetch, load_recipes, unpack

CHECKS = Path(HERE, "checks.csv")
FIELDS = ("package", "version", "platform", "sha256", "author_checksum", "antivirus", "date")
CHECKSUM_MAX_SIZE = 3_000_000
SCAN_LIMIT = "2000M" # the maximum of ClamAV
SCAN_TIME = 420_000 # milliseconds for one file
TOO_LARGE = "Heuristics.Limits.Exceeded"
ALGORITHMS = ("sha256", "sha512", "sha1")

def key(row: dict) -> tuple:
    return (row["package"], row["version"], row["platform"])

def read_checks() -> dict:
    if (not CHECKS.is_file()):
        return ({})
    with open(CHECKS, encoding="utf8", newline="") as fp:
        return ({key(row): row for row in DictReader(fp)})

def write_checks(rows: dict):
    with open(CHECKS, "w", encoding="utf8", newline="") as fp:
        writer = DictWriter(fp, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows[name] for name in sorted(rows))

# ── Checksum of the author ───────────────────────────────────────────────────

def checksum_urls(name: str, version: str, url: str) -> Iterator:
    """The names that projects usually give to their list of checksums"""
    folder, filename = url.rsplit("/", 1)
    github = match(r"https://github\.com/[^/]+/([^/]+)/", url)
    names = {name, github[1] if github else name}

    for extension in (".sha256", ".sha256sum", ".sha256.txt", ".sha512", ".sha1"):
        yield (f"{url}{extension}")
    for item in ("checksums.txt", "SHA256SUMS", "SHA256SUMS.txt", "SHA512SUMS", "SHASUMS", "sha256sums.txt",
                 "sha256sum.txt", "sha256.txt", "SHASUMS256.txt", "SHA512-SUMS.txt", "checksums.sha256",
                 "checksum.txt", "hashes.sha256", "shasum.txt"):
        yield (f"{folder}/{item}")
    for item in sorted(names):
        yield (f"{folder}/{item}_checksums.txt")
        for tag in (version, f"v{version}"):
            for end in ("_checksums.txt", "-checksums.txt", "_SHA256SUMS", "-SHA-256.txt"):
                yield (f"{folder}/{item}{'_' if end[0] == '_' else '-'}{tag}{end}")

def read_text(url: str) -> str:
    try:
        with urlopen(Request(url, headers={"User-Agent": "wcrsource"}), timeout=15) as response:
            if (int(response.headers.get("Content-Length") or 0) > CHECKSUM_MAX_SIZE):
                return ("")
            return (response.read(CHECKSUM_MAX_SIZE).decode("utf8", "replace").lower())
    except (URLError, OSError):
        return ("")

def author_checksum(name: str, version: str, url: str, path: Path) -> str:
    """Address of the list that holds the hash of the file, nothing when the author publishes none"""
    content, filename = path.read_bytes(), url.rsplit("/", 1)[1].lower()
    digests = {algorithm: new_hash(algorithm, content).hexdigest() for algorithm in ALGORITHMS}

    for address in checksum_urls(name, version, url):
        text = read_text(address)
        if (any(digest in text for digest in digests.values())):
            return (address)
        listed = [line for line in text.splitlines() if line.split()[-1:] in ([filename], [f"*{filename}"])]
        if (any(search(r"\b([0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128})\b", line) for line in listed)):
            raise SourceError(f"{name} {version}: {address} gives another hash for {filename}")
    return ("")

# ── Antivirus ────────────────────────────────────────────────────────────────

def clamscan(path: Path) -> set:
    """Names of what was found"""
    result = run(
        ["clamscan", "--no-summary", "--infected", "--recursive", f"--max-filesize={SCAN_LIMIT}",
         f"--max-scansize={SCAN_LIMIT}", "--max-files=200000", f"--max-scantime={SCAN_TIME}", "--max-recursion=20",
         "--alert-exceeds-max=yes", str(path)], capture_output=True, text=True, check=False
    )
    if (result.returncode not in (0, 1)):
        raise SourceError(f"clamscan {path.name}: {result.stderr.strip()}")
    return ({line.rsplit(": ", 1)[1].removesuffix(" FOUND") for line in result.stdout.splitlines()})

def limits(found: set) -> set:
    return ({name for name in found if name.startswith(TOO_LARGE)})

def scan(path: Path, url: str) -> str:
    """OK or partial, a detected file is an error"""
    found = clamscan(path)
    if (found and found == limits(found)):
        # more than ClamAV accepts at once: file by file
        with TemporaryDirectory(prefix="wcrcheck-") as folder:
            unpack(path, url, Path(folder, "content"), "file")
            found = clamscan(Path(folder))
    if (found - limits(found)):
        raise SourceError(f"{', '.join(sorted(found))} found")
    return ("partial" if found else "OK")

# ── Command ──────────────────────────────────────────────────────────────────

def check(recipe, version: str, platform: str, expected: str, antivirus: str) -> dict:
    path, url = fetch(recipe, version, platform, expected), recipe.url(version, platform)
    checksum = author_checksum(recipe.name, version, url, path)
    try:
        result = scan(path, url)
    except SourceError as e:
        raise SourceError(f"{recipe.name} {version} {platform}: {e} by {antivirus}") from e
    return (dict(zip(FIELDS, (
        recipe.name, version, platform, expected, checksum, f"{antivirus}: {result}", date.today().isoformat()
    ), strict=True)))

def main() -> int:
    antivirus = "/".join(run(["clamscan", "--version"], stdout=PIPE, text=True, check=True).stdout.split("/")[:2])
    rows, failures = read_checks(), 0
    variants = {(recipe.name, version, platform): (recipe, version, platform, expected)
                for recipe in load_recipes() for version, platform, expected in recipe.variants() if platform != "any"}

    rows = {name: row for name, row in rows.items() if name in variants and row["sha256"] == variants[name][3]}
    todo = [item for name, item in variants.items() if (name[0] in sys.argv[1:] if sys.argv[1:] else name not in rows)]
    with ThreadPoolExecutor(4) as pool:
        for item, job in [(item, pool.submit(check, *item, antivirus)) for item in todo]:
            try:
                row = job.result()
            except (SourceError, OSError) as e:
                print(f"error: {e}", file=sys.stderr, flush=True)
                rows.pop((item[0].name, *item[1:3]), None)
                failures += 1
                continue
            rows[key(row)] = row
            print(f"{row['package']} {row['version']} {row['platform']}: {row['antivirus']}, "
                  f"{row['author_checksum'] or 'no checksum from the author'}", flush=True)
    write_checks(rows)
    print(f"{len(todo)} file(s) checked, {failures} refused, results in {join('hosting', 'source', CHECKS.name)}.")
    return (1 if failures else 0)

if (__name__ == "__main__"):
    sys.exit(main())
