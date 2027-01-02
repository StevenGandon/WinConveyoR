"""A mirror with test packages, served over HTTP and over the WCR protocol, and the real
command line client running in a home folder of its own.

    WCR_CLI     command to test instead of cli/main.py (e.g. "dist/linux-amd64/bin/wcr")
    WCR_LIB     folder of the native library when running from sources
"""
import sys
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from json import load, loads
from os import environ, pathsep
from pathlib import Path
from shlex import split
from shutil import copytree, which
from socket import create_connection, socket
from subprocess import DEVNULL, PIPE, STDOUT, Popen, run
from threading import Thread
from time import monotonic, sleep

import pytest

ROOT = Path(__file__).resolve().parents[2]
SERVER = ROOT / "hosting" / "mirror-server"
EXAMPLES = SERVER / "examples"
START_TIMEOUT = 15
CLI_TIMEOUT = 60

sys.path.insert(0, str(SERVER))

from src.package import MirrorServer  # noqa: E402

WINDOWS = sys.platform.startswith("win")
OTHER_SYSTEM = "linux" if WINDOWS else "windows"

TOOL_CONFIG = """\
wizard:
  version: 1
  metadata:
    name: {name}
    description: "test tool"
    version: "{version}"
    deps: {deps}
    machine: {machine}
    architecture: any
  options:
    - name: GREETING
      prompt: "Greeting"
      default: hello
  install:
    steps:
      - copy:
          when: {{ os: posix }}
          from: tool.sh
          to: ${{MACHINE_BIN}}/{name}
      - chmod:
          when: {{ os: posix }}
          path: ${{MACHINE_BIN}}/{name}
          mode: 0755
      - copy:
          when: {{ os: windows }}
          from: tool.cmd
          to: ${{MACHINE_BIN}}/{name}.cmd
      - mkdir:
          path: ${{PREFIX}}/etc
      - run:
          when: {{ os: posix }}
          tool: sh
          args: ["-c", "echo ${{GREETING}} > ${{PREFIX}}/etc/{name}.conf"]
      - run:
          when: {{ os: windows }}
          tool: cmd
          args: ["/c", '.\\write_conf.cmd', "${{GREETING}}", "${{PREFIX}}/etc/{name}.conf"]
{extra}
  uninstall:
    steps:
      - remove:
          when: {{ os: posix }}
          path: ${{MACHINE_BIN}}/{name}
      - remove:
          when: {{ os: windows }}
          path: ${{MACHINE_BIN}}/{name}.cmd
      - remove:
          path: ${{PREFIX}}/etc/{name}.conf
  purge:
    steps:
      - remove_tree:
          path: ${{PREFIX}}/var/{name}
"""

# registers something in the system, then fails
BROKEN_STEPS = """\
      - env:
          name: BROKEN_HOME
          value: ${PREFIX}
      - run:
          tool: this-program-does-not-exist
"""


class Mirror:
    def __init__(self, folder: Path):
        self.folder = folder / "mirror"
        self.work = folder / "work"
        for path in (self.folder / "pkgs", self.folder / "register", self.work):
            path.mkdir(parents=True)

    def add(self, assets: Path, config: Path):
        """builds a package with wcrpackager and publishes it"""
        before = set(self.work.glob("temp/infos_*"))
        result = run([sys.executable, SERVER / "wcrpackager.py", assets, config], cwd=self.work, text=True, stdout=PIPE)
        assert result.returncode == 0, result.stdout
        infos, = set(self.work.glob("temp/infos_*")) - before
        with open(infos) as fp:
            data = load(fp)
        mirror = MirrorServer(str(self.folder), load=True)
        mirror.add_package_register(data["package"]).add_package_listing(
            data, str(infos.with_name(f"{infos.name.removeprefix('infos_')}.tar.gz")))
        mirror.write()

    def add_tool(self, name: str, version: str, deps=(), machine: str = "any", extra: str = ""):
        folder = self.work / f"{name}-{version}-{machine}"
        folder.mkdir()
        (folder / "tool.sh").write_text(f"#!/bin/sh\necho {name} {version}\n", newline="\n")
        (folder / "tool.cmd").write_text(f"@echo {name} {version}\n")
        (folder / "write_conf.cmd").write_text("@echo %~1> %2\n")
        config = self.work / f"{folder.name}.yaml"
        config.write_text(TOOL_CONFIG.format(name=name, version=version, deps=list(deps), machine=machine, extra=extra))
        self.add(folder, config)

    def archive(self, name: str) -> Path:
        path, = self.folder.glob(f"pkgs/{name}_*.gz")
        return path


class Client:
    def __init__(self, home: Path):
        self.home = home
        home.mkdir(exist_ok=True)
        self.command = split(environ["WCR_CLI"]) if "WCR_CLI" in environ else [sys.executable, str(ROOT / "cli" / "main.py")]
        self.env = dict(environ)
        if ("WCR_CLI" not in environ):      # an executable has its own copy
            self.env["WCR_ASSETS_PATH"] = str(ROOT / "assets" / "wizard")
        for name in ("WCR_ACCESS", "WCR_PUBKEY", "XDG_CONFIG_HOME"):
            self.env.pop(name, None)
        if ("WCR_LIB" in environ):
            self.env["PATH"] = f"{environ['WCR_LIB']}{pathsep}{environ['PATH']}"

        if (WINDOWS):
            local = home / "AppData" / "Local"
            self.prefix = local / "Programs"
            self.cache = local / "cache" / "wcr"
            self.env.update(USERPROFILE=str(home), LOCALAPPDATA=str(local), APPDATA=str(home / "AppData" / "Roaming"))
        else:
            self.prefix = home / ".local"
            self.cache = home / ".cache" / "wcr"
            self.env["HOME"] = str(home)

    def program(self, name: str, prefix: Path = None) -> Path:
        return (prefix or self.prefix) / "bin" / (f"{name}.cmd" if WINDOWS else name)

    def run(self, *args, status: int = 0) -> str:
        result = run([*self.command, *map(str, args)], env=self.env, cwd=self.home, text=True,
                     capture_output=True, stdin=DEVNULL, timeout=CLI_TIMEOUT)
        self.errors = result.stderr
        assert result.returncode == status, f"{args}: status {result.returncode}\n{result.stdout}\n{result.stderr}"
        return result.stdout

    def json(self, *args):
        return loads(self.run(*args, "--json"))

    def installed(self) -> set:
        return {f"{pkg['name']}:{pkg['version']}" for pkg in self.json("list")}

    def execute(self, name: str, prefix: Path = None) -> str:
        return run([self.program(name, prefix)], stdout=PIPE, text=True, check=True, env=self.env).stdout.strip()


def _free_port() -> int:
    with socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_port(port: int):
    deadline = monotonic() + START_TIMEOUT
    while True:
        try:
            create_connection(("127.0.0.1", port), 1).close()
            return
        except OSError:
            assert monotonic() < deadline, "the server did not start"
            sleep(0.05)


def _service_demo_files(work: Path) -> Path:
    """a copy for this process, as the tests may run in several; the Windows program is not
    in the repository, only its source"""
    folder = EXAMPLES / "service_demo"
    files = Path(copytree(folder / "files", work / "service_demo"))
    program = files / "wcr-service-demo.exe"

    if (WINDOWS and not program.exists() and which("gcc")):
        run(["gcc", "-Os", "-s", "-static", "-x", "c", folder / "service.c", "-o", program], check=True)
    return files


@pytest.fixture(scope="session")
def mirror(tmp_path_factory) -> Mirror:
    mirror = Mirror(tmp_path_factory.mktemp("source"))
    mirror.add_tool("tool", "1.9.0")
    mirror.add_tool("tool", "1.10.0")
    mirror.add_tool("tool", "3.0.0", machine=OTHER_SYSTEM)
    mirror.add_tool("library", "1.0.0")
    mirror.add_tool("app", "1.0.0", deps=["library"])
    mirror.add_tool("broken", "1.0.0", extra=BROKEN_STEPS)
    for version in ("1.0.0", "2.0.0"):
        mirror.add(EXAMPLES / "integration_demo" / f"files-{version}", EXAMPLES / "integration_demo" / f"config-{version}.yaml")
    mirror.add(_service_demo_files(mirror.work), EXAMPLES / "service_demo" / "config.yaml")
    mirror.add(EXAMPLES / "wizard_demo" / "files", EXAMPLES / "wizard_demo" / "config.yaml")
    return mirror


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@contextmanager
def serve(mirror: Mirror):
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(mirror.folder)))
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


@pytest.fixture(scope="session")
def http_source(mirror):
    with serve(mirror) as address:
        yield address


@contextmanager
def _wcr_server(mirror: Mirror, name: str, **settings):
    port = _free_port()
    # its messages go to a file: nobody reads a pipe, and the server stops once it is full
    with open(mirror.work / f"{name}.log", "wb") as log:
        process = Popen([sys.executable, SERVER / "wcrmirror.py", "--host=127.0.0.1", f"--port={port}"],
                        env={**environ, "WCR_DIR": str(mirror.folder), "WCR_PASSWORD": "admin", **settings},
                        cwd=mirror.work, stdout=log, stderr=STDOUT)
    try:
        _wait_port(port)
        yield f"127.0.0.1:{port}"
    finally:
        process.terminate()
        process.wait()


@pytest.fixture(scope="session")
def wcr_source(mirror):
    with _wcr_server(mirror, "protected", WCR_ACCESS="reader") as address:
        yield address


@pytest.fixture(scope="session")
def encrypted_source(mirror):
    """(address, public key)"""
    run([sys.executable, SERVER / "wcrgenkey.py", "secret"], cwd=mirror.work, check=True, stdout=PIPE)
    with _wcr_server(mirror, "encrypted", WCR_RSA=str(mirror.work / "private.pem"), WCR_RSA_PASS="secret") as address:
        yield address, mirror.work / "public.pem"


def make_client(home: Path, url: str, *options, status: int = 0) -> Client:
    client = Client(home)
    for src in client.json("source"):
        client.run("source", "remove", src["url"])
    client.run("source", "add", url, *options)
    client.run("update", status=status)
    return client


@pytest.fixture(params=["http", "wcr"])
def client(request, tmp_path) -> Client:
    if (request.param == "http"):
        return make_client(tmp_path, request.getfixturevalue("http_source"))
    return make_client(tmp_path, request.getfixturevalue("wcr_source"), "--key=reader")


@pytest.fixture
def http_client(http_source, tmp_path) -> Client:
    return make_client(tmp_path, http_source)
