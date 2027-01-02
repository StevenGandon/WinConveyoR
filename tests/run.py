#!/usr/bin/env python3
"""Runs the tests of the project, part by part, the same way here and in the CI.

    python tests/run.py                 every part
    python tests/run.py library hub     some of them
    python tests/run.py --list          what they are

doc/dev/testing.md says what each part needs."""
import sys
from argparse import ArgumentParser, RawDescriptionHelpFormatter
from os import cpu_count, environ, pathsep
from pathlib import Path
from shutil import rmtree, which
from subprocess import PIPE, run
from tempfile import mkdtemp
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = sys.platform == "win32"
PYTHON = sys.executable
NPM = which("npm") or "npm"
TEST_LIBRARY = ROOT / "dist" / "linux-amd64-test" / "lib"
SANITIZED_LIBRARY = ROOT / "dist" / "linux-amd64-asan" / "lib"
SANITIZER = {"UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1", "ASAN_OPTIONS": "detect_leaks=1"}

class Step:
    def __init__(self, *command, folder: str = ".", env: dict = None):
        self.command = [str(item) for item in command]
        self.folder = ROOT / folder
        self.env = env or {}

    def run(self, env: dict) -> bool:
        print(f"\n$ {' '.join(self.command)}", flush=True)
        try:
            return (run(self.command, cwd=self.folder, env={**env, **self.env}).returncode == 0)
        except FileNotFoundError:
            print(f"{self.command[0]} is not installed")
            return (False)

def tests(*arguments, **options) -> Step:
    return (Step(PYTHON, "-m", "pytest", "-q", "-rs", *arguments, **options))

def measured(folder: str, *code, minimum: int) -> list:
    """the tests of a folder, with the coverage of the code they are for"""
    return ([tests(folder, *(f"--cov={item}" for item in code), "--cov-config=tests/coverage.ini",
                   "--cov-report=term", f"--cov-fail-under={minimum}")])

def library_environment(folder: Path) -> dict:
    return ({"WCR_LIB": str(folder)})

def preload() -> dict:
    """a program that is not sanitized, Python, can only load a sanitized library this way"""
    libraries = [run(["gcc", f"-print-file-name={name}"], stdout=PIPE, text=True).stdout.strip() for name in ("libasan.so", "libubsan.so")]
    # Python itself does not free everything
    return ({"LD_PRELOAD": " ".join(libraries), "ASAN_OPTIONS": "detect_leaks=0", "UBSAN_OPTIONS": SANITIZER["UBSAN_OPTIONS"]})

def parallel() -> list:
    return ([f"-n{min(cpu_count() or 1, 4)}", "--dist=loadgroup"])

def integration_library() -> dict:
    # on another system, the library of the normal build is found by the client itself
    return ({} if "WCR_LIB" in environ or not TEST_LIBRARY.is_dir() else library_environment(TEST_LIBRARY))

def library_coverage() -> list:
    """what the unit tests and the client have used of the library, when it was built for that"""
    if (not TEST_LIBRARY.is_dir()):
        return ([])
    return ([Step("gcovr", "-r", ".", "build/linux-amd64-test", "--filter", "lib/libwconr/src/", "--xml-pretty", "--xml",
                  "coverage.xml", "--print-summary", "--fail-under-line", 80)])

# part: (what it is, its steps). The minimum coverages follow what is measured, a little lower.
PARTS = {
    "library": ("C library: unit tests", lambda: [
        Step("bash", "scripts/lib/build_linux-test.sh")]),
    "memory": ("C library under AddressSanitizer and UBSan: unit and integration tests", lambda: [
        Step("bash", "scripts/lib/build_linux-asan.sh", env=SANITIZER),
        tests("tests/integration", *parallel(), env={**library_environment(SANITIZED_LIBRARY), **preload()})]),
    "clients": ("wcr, wcr-daemon and the whole path from the server to the installed package", lambda: [
        tests("cli/src/tests", "--cov=cli", "--cov-config=tests/coverage.ini", "--cov-report="),
        tests("daemon/src/tests", "--cov=daemon", "--cov-append", "--cov-config=tests/coverage.ini", "--cov-report="),
        tests("tests/integration", *parallel(), "--cov=cli", "--cov=daemon", "--cov-append", "--cov-config=tests/coverage.ini",
              "--cov-report=term", "--cov-fail-under=80", env=integration_library()),
        *library_coverage()]),
    "wrapper": ("Python package libwconr", lambda: [tests("lib/wrappers/python/tests")]),
    "server": ("Package server and its tools", lambda: measured("hosting/mirror-server/tests", "hosting/mirror-server", minimum=60)),
    "source": ("Recipes of the packages and wcrsource", lambda: measured("hosting/source/tests", "hosting/source", minimum=55)),
    "containers": ("Docker servers: HTTP, access key, HTTPS, certificates", lambda: [tests("hosting/tests")]),
    "hub": ("API of the community hub", lambda: measured("api/tests", "api", minimum=90)),
    "gui": ("Graphical interface: types, rules, unit tests", lambda: [
        Step(NPM, "run", "lint", folder="gui"), Step(NPM, "run", "typecheck", folder="gui"), Step(NPM, "test", folder="gui")]),
    "tools": ("Development tools and links of the documentation", lambda: [tests("tests/tools")]),
    "lint": ("Static analysis of the Python, shell, Ansible and workflow files", lambda: [
        Step("ruff", "check", "."),
        Step("mypy"),
        *(Step("mypy", ".", "--explicit-package-bases", folder=folder)
          for folder in ("api", "daemon", "lib/wrappers/python")),
        Step("bash", "-c", "git ls-files '*.sh' '*.sh.in' | xargs shellcheck --severity=warning"),
        Step("actionlint", "-shellcheck=", "-pyflakes="),
        Step("ansible-lint", "deploy.yml", folder="ansible")]),
    "lint-c": ("Formatting and static analysis of the C library, after its build", lambda: [
        Step("bash", "-c", "clang-format --dry-run -Werror lib/libwconr/src/*.c"),
        Step("bash", "-c", "ls lib/libwconr/src/*.c | xargs -P4 -n3 clang-tidy-18 --quiet -p build/linux-amd64-test")])
}
NOT_IN_ENVIRONMENT = {"hub": {"SECRET_KEY": "only-for-the-tests-of-the-project"}}

def run_part(name: str) -> bool:
    data = mkdtemp(prefix="wcr-coverage-")
    env = {**environ, "WCR_COVERAGE_DATA": str(Path(data) / "coverage")}

    for variable, value in NOT_IN_ENVIRONMENT.get(name, {}).items():
        env.setdefault(variable, value)
    # the tools installed next to this Python, without activating anything
    env["PATH"] = f"{Path(PYTHON).parent}{pathsep}{env['PATH']}"
    try:
        # a failure does not hide the next ones
        results = [step.run(env) for step in PARTS[name][1]()]
        return (all(results))
    finally:
        rmtree(data, ignore_errors=True)

def report(results: list):
    lines = [(name, "passed" if passed else "FAILED", f"{duration:.0f} s") for name, passed, duration in results]

    print()
    for name, state, duration in lines:
        print(f"{name:<12} {state:<8} {duration}")
    if ("GITHUB_STEP_SUMMARY" in environ):
        with open(environ["GITHUB_STEP_SUMMARY"], 'a', encoding="utf-8") as fp:
            fp.write("| Part | Result | Time |\n|---|---|---|\n")
            fp.writelines(f"| {name}: {PARTS[name][0]} | {state} | {duration} |\n" for name, state, duration in lines)

def main() -> int:
    parser = ArgumentParser(description=__doc__, formatter_class=RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", metavar="part")
    parser.add_argument("--list", action="store_true", help="show the parts")
    args = parser.parse_args()
    unknown = [name for name in args.parts if name not in PARTS]

    if (unknown):
        parser.error(f"unknown part: {', '.join(unknown)} (known: {', '.join(PARTS)})")
    if (args.list):
        for name, (description, _) in PARTS.items():
            print(f"{name:<12} {description}")
        return (0)

    results = []
    for name in args.parts or PARTS:
        print(f"\n===== {name}: {PARTS[name][0]} =====", flush=True)
        start = monotonic()
        results.append((name, run_part(name), monotonic() - start))
    report(results)
    return (0 if all(passed for _, passed, _ in results) else 1)

if (__name__ == "__main__"):
    sys.exit(main())
