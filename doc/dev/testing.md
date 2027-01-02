# Tests

One command runs them, on your computer as in the CI:

```bash
pip install -r tests/requirements.txt    # once
python tests/run.py                      # everything
python tests/run.py server tools         # some parts
```

| Part | What it tests | Also needs |
|------|---------------|------------|
| `library` | C library: unit tests | `libxml2-dev libcriterion-dev cmake gcc` |
| `memory` | C library under AddressSanitizer and UBSan, unit and integration tests | the same, and the clients |
| `clients` | `wcr`, `wcr-daemon`, and the whole path from the server to the installed package | `library` first, `hosting/mirror-server/requirements.txt`, `api/requirements.txt`, `./lib/wrappers/python` |
| `wrapper` | Python package `libwconr` | `./lib/wrappers/python` |
| `server` | Package server and its tools | `hosting/mirror-server/requirements.txt` |
| `source` | Recipes of the official packages, `wcrsource` | the same |
| `containers` | Docker servers: HTTP, access key, HTTPS, certificates | Docker |
| `hub` | API of the hub | `api/requirements-dev.txt`, PostgreSQL: `(cd api && docker compose up -d db)` |
| `gui` | Graphical interface: types, rules, unit tests | Node.js 22, `(cd gui && npm ci)` |
| `tools` | `header_gen`, links of the documentation | |
| `lint` | Static analysis of Python, shell, Ansible and workflows | `shellcheck` |
| `lint-c` | Formatting and static analysis of the C library | `library` first, `clang-tidy-18` |

A `requirements.txt` or a folder is for `pip install -r` or `pip install`, the rest for `apt`.

## In the CI

| Workflow | What it runs |
|----------|--------------|
| `test` | Every part, on Linux |
| `build` | Integration tests with the built programs, on Windows, Linux and macOS. On Windows and Linux, the packages whose recipe changed are installed, started and removed, in six parts. The built graphical interface is started and used on the three systems |
| `installers` | Installs each installer, starts every program, installs and removes a package. Before each release, and when a pull request changes an installer |
| `package-source` | Deploys a small source on the runner, twice |
| `dependencies` | Known vulnerabilities of the dependencies, every week and when they change |

Two jobs sum up the others, to require them before a merge: `all-tests` and `all-builds`.

## Integration tests

They start an HTTP server and a `wcrmirror` with small packages, then run the client in an
empty home folder. By default they use the source code. To test built programs:

```bash
WCR_CLI=dist/linux-amd64/bin/wcr WCR_DAEMON=dist/linux-amd64/bin/wcr-daemon python -m pytest
```

| Variable | Meaning |
|----------|---------|
| `WCR_CLI` | Client to test |
| `WCR_DAEMON` | Service to test |
| `WCR_LIB` | Folder of the library, when the client runs from the source |

`WCR_LIB` also works outside the tests, with `cli/main.py` and `daemon/main.py`.

`test_hub.py` starts the real API of the hub, and `test_protected_sources.py` servers with a
password and with certificates. `test_windows.py` runs on Windows only.

## Where to add a test

| You change | Add a test in |
|------------|---------------|
| A C function | `tests/units/libwconr` |
| A command, an option, an instruction | `tests/integration` |
| The service | `daemon/src/tests` |
| The compiler, the server or one of its tools | `hosting/mirror-server/tests` |
| A Docker image or the Caddy or Apache configuration | `hosting/tests` |
| A request of the hub | `api/tests` |
| A page of the graphical interface | `gui/tests/unit` |
| An installer | `installer/check_programs.py`, `installer/*/test.*` |

Test the failure as well as the success: a missing file, a wrong checksum, a step that fails
halfway. After a bug, first write the test that fails because of it.

To run one test, use `pytest` directly: `python -m pytest tests/integration -k protected`.

## Coverage

A part fails below its minimum: 80 % of the lines for the clients, and for the library
(unit tests and `clients` together), 90 % for the
API of the hub, 70 % for the graphical interface. The others are in `tests/run.py`. When you add
tests, raise the minimum.

## Style

`lint` and `lint-c` check it. To fix the C files: `clang-format -i lib/libwconr/src/*.c`, and
the unused imports: `ruff check --fix`. Read what `--fix` changed: another file may use the
import.

The rules are in `ruff.toml`, `mypy.ini`, `lib/.clang-format` and `lib/.clang-tidy`.
