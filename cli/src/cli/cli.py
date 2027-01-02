import sys
from contextlib import contextmanager
from difflib import get_close_matches
from itertools import chain
from json import dumps
from os import environ
from os.path import abspath, basename, expanduser, isfile
from re import compile as compile_regex
from re import match, split
from shutil import get_terminal_size as terminal_size
from signal import SIG_IGN, SIGINT, SIGTERM, signal
from textwrap import wrap
from time import monotonic

from libwconr import *

from .. import api_client
from ..arghandler import *
from ..graphic import *
from ..packaging import get_resource, get_version
from .procedure import Procedure

PROGRAM = "wcr"
CONFIG_PATH = "~/.config/wcr/config"
EXIT_INTERRUPTED = 130

PROTO_HTTP = protocol_type.PROT_HTTP.value
PROTO_WCR = protocol_type.PROT_WCR.value
PROTO_NAMES = {"http": PROTO_HTTP, "wcr": PROTO_WCR}

# sources of a machine without configuration: (protocol, address), tried in this order
DEFAULT_SOURCES = (
    (PROTO_HTTP, "https://91.134.65.7"),
)

CHECK_UNKNOWN = -1
CHECK_MISMATCH = 0
CHECK_OK = 1

PROBLEMS = (wcr_event_type.WCR_EVENT_WARNING, wcr_event_type.WCR_EVENT_ERROR)

# "[ERROR] wcr_open: ..." -> "...": the level is a colour, the C function helps nobody
EVENT_PREFIX = compile_regex(r"^\[[A-Z]+\] (?:\w+: )?")
# messages of the library that tell which step is running; an unknown one changes nothing
DOWNLOAD_STEP = compile_regex(r"install: downloading (\S+)")
DEPENDENCY_STEP = compile_regex(r"install: '(\S+)' (\S+) installed successfully")
STEPS = (
    (compile_regex(r"install: resolving '(\S+)'"), "Resolving {}"),
    (compile_regex(r"install: SHA256 verified"), "Unpacking"),
    (compile_regex(r"wizard: running section 'uninstall"), "Removing files"),
    (compile_regex(r"wizard: running section"), "Installing files"),
    (compile_regex(r"wizard: undoing"), "Undoing the installation")
)

# parameters that protect a source: name of the setting in the library
SOURCE_PARAMETERS = {
    "key": "access_key", "user": "access_user", "pubkey": "server_pubkey_path",
    "ca": "ca_file", "cert": "client_cert", "cert-key": "client_key"
}
# field of `source list --json`: what the list shows
SOURCE_FLAGS = {"protected": "protected", "encrypted": "encrypted", "ca": "own authority", "cert": "client certificate"}

class CommandError(Exception):
    """Stops a command: the message is shown and the exit status is 1."""

class CLI:
    # name: (aliases, arguments, description, method)
    COMMANDS: dict = {
        "install": (
            ("-i", "--install"),
            "<package>[:version][@arch][#machine]...",
            "Install packages",
            "install_package",
        ),
        "uninstall": (("--uninstall", "remove"), "<package>[:version]...", "Uninstall packages", "uninstall_package"),
        "purge": ((), "<package>[:version]...", "Uninstall packages and delete their data", "purge_package"),
        "autoremove": ((), "", "Uninstall the dependencies that nothing needs any more", "remove_orphans"),
        "upgrade": ((), "[package]...", "Upgrade all packages (or some)", "upgrade_packages"),
        "update": (("-u", "--update"), "[package]", "Sync the package lists (and show one package)", "update_sources"),
        "list": (("--list",), "", "List installed packages", "list_packages"),
        "outdated": ((), "", "List the installed packages with a newer version", "list_outdated"),
        "search": ((), "[text]", "Search available packages", "search_packages"),
        "info": ((), "<package>[:version]", "Show the builds of a package, or one in detail", "info_package"),
        "check": ((), "[package][:version]", "Check the package lists, or an installed package", "check_package"),
        "options": ((), "<package>", "Show the install options of a package", "options_package"),
        "integrations": ((), "[package]", "Show what packages registered in the system", "list_integrations"),
        "source": (
            ("sources",),
            "[add|set|remove] [http|wcr] [address]",
            "Show or change the sources",
            "manage_sources",
        ),
        "clean": ((), "", "Delete the downloaded archives", "clean_cache"),
        "download": (("-d", "--download"), "<url> [folder]", "Download a file", "download_file"),
        "register": ((), "", "Create an account on the community hub", "register_user"),
        "login": ((), "", "Log in to the community hub", "login_user"),
    }

    OPTION_TABLE: dict = {
        "help": (("-h", "--help", "-?", "/?", "/h"), "Display this help message"),
        "version": (("-v", "--version"), "Display the version"),
        "yes": (("-y", "--yes"), "Never ask questions, use the default options"),
        "json": (("--json",), "Print results as JSON (default when piped)"),
        "verbose": (("--verbose",), "Show every step of the library"),
        "nocolor": (("--no-color", "-ncolor"), "Disable color rendering"),
        "noansi": (("--no-ansi", "-nansi"), "Disable ansi rendering"),
        "ascii": (("--ascii", "-ascii"), "Rendering only in ascii")
    }

    PARAMETER_TABLE: dict = {
        "prefix": (("-p", "--prefix"), "Install prefix (default: ~/.local, or %LOCALAPPDATA%\\Programs)"),
        "set": (("-s", "--set"), "Package options: NAME=value[,NAME=value...]"),
        "procedure": (("-P", "--procedure"), "Replace the package procedure (.yaml or .WIZARD)"),
        "source": (("--source",), "install, options: use this source only, without saving it"),
        "key": (("--key",), "source add, set: access key (password) of the source, '-' asks for it"),
        "user": (("--user",), "source add, set: user name sent with the access key over HTTPS (default: wcr)"),
        "pubkey": (("--pubkey",), "source add, set: public key file of the server (wcr protocol)"),
        "ca": (("--ca",), "source add, set: certificate file to trust for this source (HTTPS)"),
        "cert": (("--cert",), "source add, set: certificate file shown to the server (HTTPS)"),
        "cert-key": (("--cert-key",), "source add, set: private key file of --cert"),
        "terminal-support": (("-ts", "--terminal-support"), "Define a specific generic terminal support"),
        "charset": (("-chst", "--charset"), "Define a specific generic charset")
    }

    def __init__(self):
        self.wcr = None
        self.argparser = None
        self._graphic = None
        self._live = None
        self._held_messages = None
        self._details = []              # errors of the library, shown with the failure they explain
        self._download_name = None      # package being downloaded
        self._working_on = None         # package asked by the user, while the library works
        self._interrupted = False

        self.patterns = [
            PatternLoader(get_resource("assets/cli/graphic/patterns/pattern_loading.xml"))
        ]

        self._protect_output()
        self._parse_arguments()
        self._build_graphic_ui()

        signal(SIGINT, self._interrupt)
        signal(SIGTERM, self._interrupt)

    # ── Terminal ──

    # a package description may hold characters the Windows console cannot show
    def _protect_output(self):
        for stream in (sys.stdout, sys.stderr):
            if (hasattr(stream, "reconfigure")):
                stream.reconfigure(errors="replace")

    def _build_graphic_ui(self):
        self._rich = is_terminal(sys.stdout)
        ansi_settings = self._determine_term_support() if self._rich else "noansi"
        charset = self._determine_charset() if self._rich else "ascii"

        self._deploy_patterns(ansi_settings, charset)
        self._graphic = Graphic(GraphicSettings(
            ansi_settings != "noansi",
            ansi_settings not in ("colorless", "noansi"),
            mode=MODE_DISPLAY_SIMPLE if ansi_settings != "noansi" else MODE_DISPLAY_NO_ANIMATION
        ))
        self._style = Style(self._graphic._settings.color, charset)
        self._live = LiveLine(self._graphic, self._style)

    def _determine_charset(self) -> str:
        user_defined = self.get_arg("charset")

        if (self.has_opt("ascii")):
            return ("ascii")
        if (user_defined):
            if (user_defined not in CHARSET_PRIORITY):
                raise ArgumentHandlerException(f"Charset '{user_defined}' not supported.")
            return (user_defined)
        return ("utf8" if supports_unicode(sys.stdout) else "ascii")

    def _determine_term_support(self) -> str:
        user_defined = self.get_arg("terminal-support")
        term = environ.get("TERM", "")

        if (self.has_opt("noansi") or not enable_ansi()):
            return ("noansi")
        if (self.has_opt("nocolor") or "NO_COLOR" in environ):
            return ("colorless")
        if (user_defined):
            if (user_defined not in STANDARD_PRIORITY):
                raise ArgumentHandlerException(f"Terminal standard '{user_defined}' not supported.")
            return (user_defined)

        if (term in ("dumb", "xterm-old")):
            return ("noansi")
        for standard in ("256color", "88color"):
            if (standard in term):
                return (standard)
        # every terminal of today has colours, but not all of them say so in their name
        return ("colorless" if term.startswith("vt") or not (term or WINDOWS) else "16color")

    def _deploy_patterns(self, standard: str, charset: str) -> None:
        for item in self.patterns:
            item.deploy(standard, charset, _globals=globals(), _locals={})

    # ── Arguments ──

    def _parse_arguments(self):
        settings = ArgumentParserSettings()

        for item in chain(*(aliases for aliases, _ in CLI.OPTION_TABLE.values())):
            settings.define_option(item)
        for item in chain(*(aliases for aliases, _ in CLI.PARAMETER_TABLE.values())):
            settings.define_parameter(item)
        settings.validate()

        self.argparser = ArgumentParser(sys.argv[1:], settings)
        for item in self.argparser.arguments[1:]:
            if (match(r"--?[A-Za-z]", item.value)):
                raise ArgumentHandlerException(f"unknown option '{item.value}' (use -h for help).")

    def has_opt(self, name: str) -> bool:
        return (any(alias in self.argparser.options for alias in CLI.OPTION_TABLE[name][0]))

    def get_arg(self, name: str) -> str | None:
        for alias in CLI.PARAMETER_TABLE[name][0]:
            if (alias in self.argparser.parameters):
                return (self.argparser.parameters[alias].value)
        return (None)

    def _argument(self, index: int) -> str | None:
        # arguments[0] is the command itself
        if (len(self.argparser.arguments) > index):
            return (self.argparser.arguments[index].value)
        return (None)

    def _required(self, index: int, missing: str) -> str:
        value = self._argument(index)

        if (value is None):
            raise CommandError(missing)
        return (value)

    def _packages(self) -> list:
        """every package of the command line, once"""
        self._required(1, "no package name provided.")
        return (list(dict.fromkeys(item.value for item in self.argparser.arguments[1:])))

    def _check_argument_count(self, command: str):
        accepted = CLI.COMMANDS[command][1]
        given = self.argparser.arguments[1:]

        if (not accepted.endswith("...") and len(given) > len(accepted.split())):
            raise CommandError(f"unexpected argument '{given[len(accepted.split())].value}' (use -h for help).")

    def _find_command(self) -> str | None:
        word = self._argument(0)

        if (word in CLI.COMMANDS):
            return (word)
        for name, (aliases, *_) in CLI.COMMANDS.items():
            if (word in aliases):
                return (name)
        return (None)

    def _prefix(self) -> str | None:
        prefix = self.get_arg("prefix")

        return (abspath(expanduser(prefix)) if prefix else None)

    def _is_interactive(self) -> bool:
        return (is_terminal(sys.stdin) and not self.has_opt("yes"))

    # ── Output ──

    # In a terminal the commands show symbols, colours and tables. Anywhere else (file, script,
    # graphical interface) they keep the plain lines that other programs read: `plain` below.

    def _write(self, stream, text: str):
        with self._live.paused():
            stream.write(f"{text}\n")
            stream.flush()

    def _say(self, text: str = ""):
        self._write(sys.stdout, text)

    def _complain(self, text: str):
        self._write(sys.stderr, text)

    def _succeed(self, plain: str, text: str):
        self._say(self._style.ok(text) if self._rich else plain)

    def _fail(self, command: str, reason):
        """The reason first, then what the library said about it."""
        reason = f"{reason}"
        if (not self._rich):
            self._complain(f"{PROGRAM} {command}: {reason}")
            return
        details, self._details = self._details, []
        self._complain("\n".join((self._style.error(f"{reason[:1].upper()}{reason[1:]}"),
                                  *(self._style.dim(f"    {detail}") for detail in details))))

    def _warn(self, text: str):
        self._complain(self._style.warning(text) if self._rich else f"{PROGRAM}: warning: {text}")

    def _say_table(self, headers: tuple, rows: list, summary: str = ""):
        self._say(self._style.table(headers, rows))
        if (summary):
            self._say(f"\n{summary}")

    def _hint(self, command: str) -> str:
        return (self._style.cyan(f"{PROGRAM} {command}"))

    @contextmanager
    def _working(self, text: str, package: str = None):
        """Around the calls of the library that may last: shows what is going on, and names
        the package that the messages of the library are about."""
        if (self._interrupted):
            raise KeyboardInterrupt()
        if (self._rich and not self._live.animated):
            self._say(f"{text}...")
        self._live.start(text)
        self._working_on = package
        try:
            yield
        finally:
            self._working_on, self._download_name = None, None
            self._live.stop()

    def _as_json(self) -> bool:
        return (self.has_opt("json") or not is_terminal(sys.stdout))

    def _say_json(self, value):
        self._say(dumps(value))

    def show_help(self) -> int:
        style = self._style
        width = min(terminal_size().columns, 100) if self._rich else 100
        col = 32

        def section(title: str, entries):
            lines.extend(("", style.bold(title)))
            for name, arguments, description in entries:
                left = f"{style.cyan(name)} {arguments}".rstrip()
                texts = wrap(description, max(width - col - 2, 20))
                if (text_width(left) >= col):
                    lines.append(f"  {left}")
                else:
                    lines.append(f"  {pad(left, col)}{texts.pop(0)}")
                lines.extend(f"  {' ' * col}{text}" for text in texts)

        lines = [f"{style.bold('Usage:')} {PROGRAM} <command> [arguments] [options]"]
        section(
            "Commands:",
            ((name, arguments, description) for name, (_, arguments, description, _) in CLI.COMMANDS.items()),
        )
        section(
            "Options:", ((', '.join(aliases), "", description) for aliases, description in CLI.OPTION_TABLE.values())
        )
        section("Parameters (--name=value or --name value):",
                ((', '.join(aliases), "", description) for aliases, description in CLI.PARAMETER_TABLE.values()))
        lines.extend(
            (
                "",
                f"Terminal supports: {', '.join(STANDARD_PRIORITY)}",
                f"Charsets: {', '.join(CHARSET_PRIORITY)}",
                f"Configuration: {CONFIG_PATH}",
                "",
                style.bold("Examples:"),
            )
        )
        lines.extend(f"  {PROGRAM} {example}" for example in (
            "update", "search gcc", "install gcc", "install gcc:13.2.0 --prefix=~/tools", "source add http://mirror.example.org"
        ))
        self._say('\n'.join(lines))
        return (0)

    # ── Library events ──

    def _on_event(self, event_type, message, bytes_done, bytes_total):
        if (event_type == wcr_event_type.WCR_EVENT_PROGRESS):
            if (bytes_total > 0):
                self._live.set_progress(self._download_name or message, bytes_done, bytes_total)
            return
        if (event_type not in PROBLEMS):
            self._follow_steps(message)
            if (not self.has_opt("verbose")):
                return
        if (self._held_messages is not None and (event_type == wcr_event_type.WCR_EVENT_ERROR or self._hold_warnings)):
            self._held_messages.append((event_type, message))
            return
        self._show_message(event_type, message)

    def _follow_steps(self, message: str):
        download = DOWNLOAD_STEP.search(message)
        dependency = DEPENDENCY_STEP.search(message)

        if (download):
            self._download_name = download[1]
            self._live.set_text(f"Downloading {download[1]}")
            return
        if (message.startswith("[INFO] install:")):
            self._download_name = None
        if (dependency and self._rich and self._working_on not in (None, dependency[1])):
            self._say(self._style.ok(f"{dependency[1]} {dependency[2]} {self._style.dim('dependency')}"))
        for pattern, text in STEPS:
            step = pattern.search(message)
            if (step):
                self._live.set_text(text.format(*step.groups()))
                return

    def _show_message(self, event_type, message):
        if (not self._rich):
            self._complain(message)
        elif (event_type == wcr_event_type.WCR_EVENT_ERROR and not self.has_opt("verbose")):
            detail = EVENT_PREFIX.sub("", message)
            if (detail not in self._details):       # every source says the same
                self._details.append(detail)
        elif (event_type == wcr_event_type.WCR_EVENT_ERROR):
            self._complain(self._style.error(EVENT_PREFIX.sub("", message)))
        elif (event_type == wcr_event_type.WCR_EVENT_WARNING):
            self._complain(self._style.warning(EVENT_PREFIX.sub("", message)))
        else:
            self._complain(self._style.dim(message))

    # With several sources, the errors of one do not matter when another one works:
    # they are only shown if the whole search fails.
    def _hold_errors(self, warnings: bool = False):
        self._held_messages = []
        self._hold_warnings = warnings

    def _release_errors(self, show: bool) -> list:
        messages, self._held_messages = self._held_messages or [], None

        if (show):
            for event_type, message in messages:
                self._show_message(event_type, message)
        return (messages)

    # ── Sources ──

    def _only_source(self) -> dict | None:
        """--source: the one to use for this run. The configured sources stay as they are,
        the library saves every change of them."""
        address = self.get_arg("source")

        return ({"proto": self._protocol_of(address), "url": address} if address else None)

    def _protocol_of(self, address: str) -> int:
        return (PROTO_HTTP if address.startswith(("http://", "https://")) else PROTO_WCR)

    def _sources(self) -> list:
        sources = self.wcr.get_sources()

        if (not sources):
            raise CommandError(f"no source configured, add one with '{PROGRAM} source add <address>'.")
        return (sources)

    def _search_sources(self, spec: str) -> list:
        only = self._only_source()

        if (not only):
            return (self.wcr.find_package(spec))
        meta = self.wcr.get_package_metadata(only["proto"], only["url"], spec)
        return ([(only, meta)] if meta else [])

    def _find_package(self, spec: str) -> list:
        """[(source, metadata)], the source with the most recent version first."""
        if (not self._only_source()):
            self._sources()
        self._hold_errors()
        with self._working(f"Looking for {spec}"):
            found = self._search_sources(spec)
        self._release_errors(show=not found)
        if (not found):
            raise CommandError(f"'{spec}' not found in {self.get_arg('source') or 'any source'}.")
        return (found)

    def _proto_name(self, proto: int) -> str:
        return ("wcr" if proto == PROTO_WCR else "http")

    def _parse_source(self) -> tuple:
        """source add [http|wcr] <address>: without protocol, http(s):// tells which one it is."""
        first = self._required(2, "no address provided.")

        if (first in PROTO_NAMES):
            return (PROTO_NAMES[first], self._required(3, "no address provided."))
        return (self._protocol_of(first), first)

    def manage_sources(self) -> int:
        action = self._argument(1)

        if (action == "add"):
            return (self._add_source())
        if (action == "set"):
            return (self._set_source())
        if (action == "remove"):
            return (self._remove_source())
        if (action not in (None, "list")):
            raise CommandError(f"unknown action '{action}', expected add, set, remove or list.")

        sources = [{"url": src["url"], "proto": self._proto_name(src["proto"]),
                    "protected": "access_key" in src, "encrypted": "server_pubkey_path" in src,
                    "user": src.get("access_user"), "pubkey": src.get("server_pubkey_path"), "ca": src.get("ca_file"),
                    "cert": src.get("client_cert"), "cert_key": src.get("client_key")}
                   for src in self.wcr.get_sources()]
        if (self._as_json()):
            self._say_json(sources)
            return (0)
        if (not sources):
            self._say(f"No source configured, add one with {self._hint('source add <address>')}.")
            return (0)
        self._say_table(
            ("PROTOCOL", "ADDRESS", "ACCESS"),
            [
                (src["proto"], src["url"], ", ".join(label for name, label in SOURCE_FLAGS.items() if src[name]))
                for src in sources
            ],
            f"{plural(len(sources), 'source')} configured in {CONFIG_PATH}.",
        )
        return (0)

    def _source_file(self, name: str) -> str | None:
        path = self.get_arg(name)

        if (not path):
            return (path)
        # the daemon reads the same configuration from another folder
        path = abspath(expanduser(path))
        if (not isfile(path)):
            raise CommandError(f"--{name}: '{path}' not found.")
        return (path)

    def _source_key(self) -> str | None:
        """--key - keeps the key out of the history of the shell and of the list of processes."""
        key = self.get_arg("key")

        if (key != "-"):
            return (key)
        if (not is_terminal(sys.stdin)):
            return (sys.stdin.readline().rstrip("\r\n"))
        from getpass import getpass
        return (getpass("Access key: "))

    def _source_settings(self, proto: int, url: str) -> dict:
        """The protection given on the command line: an empty value removes a setting."""
        given = [name for name in SOURCE_PARAMETERS if self.get_arg(name) is not None]
        used = [name for name in given if self.get_arg(name)]

        for name in used:
            if (proto == PROTO_WCR and name in ("user", "ca", "cert", "cert-key")):
                raise CommandError(f"--{name} is for HTTPS sources, a wcr source is protected with --key and --pubkey.")
            if (proto == PROTO_HTTP and name == "pubkey"):
                raise CommandError("--pubkey is for wcr sources, use --ca for the certificate of an HTTPS server.")
            if (name in ("ca", "cert", "cert-key") and not url.startswith("https://")):
                raise CommandError(f"--{name} needs an https:// address.")
        readers = {"key": self._source_key, "user": lambda: self.get_arg("user")}
        values = {name: readers[name]() if name in readers else self._source_file(name) for name in given}
        if (values.get("key") and url.startswith("http://")):
            self._warn("anyone on the network can read the access key sent to an http:// address, prefer https://.")
        return ({SOURCE_PARAMETERS[name]: value for name, value in values.items()})

    def _configure_source(self, url: str, settings: dict):
        sources = self.wcr.get_sources()
        index = [src["url"] for src in sources].index(url)
        merged = {**sources[index], **settings}

        if (merged.get("client_key") and not merged.get("client_cert")):
            raise CommandError("--cert-key goes with --cert.")
        if (settings and self.wcr.source_configure(index, **settings) != 0):
            raise CommandError(f"cannot change '{url}'.")

    def _set_source(self) -> int:
        url = self._required(2, "no address provided.")
        source = next((src for src in self.wcr.get_sources() if src["url"] == url), None)

        if (not source):
            raise CommandError(f"'{url}' is not a configured source.")
        settings = self._source_settings(source["proto"], url)
        if (not settings):
            raise CommandError(
                f"nothing to change, give one of {', '.join(f'--{name}' for name in SOURCE_PARAMETERS)}."
            )
        self._configure_source(url, settings)
        self._save_config()
        self._succeed(f"{PROGRAM} source: '{url}' changed.", f"{url} changed")
        return (0)

    def _add_source(self) -> int:
        proto, url = self._parse_source()
        known = [src["url"] for src in self.wcr.get_sources()]

        if (proto == PROTO_HTTP and not url.startswith(("http://", "https://"))):
            url = f"http://{url}"
        settings = self._source_settings(proto, url)
        if (settings.get("client_key") and not settings.get("client_cert") and url not in known):
            raise CommandError("--cert-key goes with --cert.")
        if (url not in known):
            if (self.wcr.add_source(proto, url) != 0):
                raise CommandError(f"cannot add '{url}'.")
        self._configure_source(url, settings)
        self._save_config()
        self._succeed(f"{PROGRAM} source: '{url}' added, run '{PROGRAM} update' to fetch its packages.",
                      f"{url} added, run {self._hint('update')} to fetch its packages.")
        return (0)

    def _remove_source(self) -> int:
        url = self._required(2, "no address provided.")

        if (self.wcr.remove_source(url) != 0):
            raise CommandError(f"'{url}' is not a configured source.")
        self._save_config()
        self._succeed(f"{PROGRAM} source: '{url}' removed.", f"{url} removed.")
        return (0)

    def update_sources(self) -> int:
        package_name = self._argument(1)
        sources = self._sources()
        failed = 0
        # with a package, stdout is for its variants
        report = self._complain if package_name else self._say

        for src in sources:
            if (not self._rich):
                report(f"{PROGRAM} update: syncing from {src['url']}...")
            if (not self._sync(src)):
                failed += 1
            elif (self._rich):
                report(self._style.ok(src["url"]))

        if (failed == len(sources)):
            raise CommandError("all sources failed.")
        self._save_config()
        if (package_name):
            return (self._show_variants(package_name))
        if (self._rich and failed):
            self._say(
                self._style.warning(f"Package lists updated, except {plural(failed, 'source')} of {len(sources)}.")
            )
        else:
            self._succeed(f"{PROGRAM} update: ok.", "Package lists updated.")
        return (0)

    def _sync(self, src: dict) -> bool:
        if (self._rich):
            self._hold_errors(warnings=True)
        with self._working(f"Syncing {src['url']}"):
            synced = self.wcr.sync_package_list(src["proto"], src["url"]) == 0
        if (not self._rich):
            if (not synced):
                self._complain(f"{PROGRAM} update: sync failed for {src['url']}.")
            return (synced)

        # one line says it all, unless the user wants everything
        messages = self._release_errors(show=synced or self.has_opt("verbose"))
        if (not synced):
            reasons = [message for event_type, message in messages if event_type == wcr_event_type.WCR_EVENT_ERROR]
            self._complain(
                self._style.error(self._unreachable(src["url"], [EVENT_PREFIX.sub("", reason) for reason in reasons]))
            )
        return (synced)

    def _unreachable(self, url: str, reasons: list) -> str:
        """the last error is the one that made it fail; it often starts with the address"""
        reason = split(r"^\S*://\S*: ", reasons[-1])[-1] if reasons else "no answer"

        return (f"{url}  {self._style.dim(reason)}")

    # ── Packages ──

    def _parse_set_option(self) -> dict:
        options = {}

        # a comma belongs to the value unless another NAME= follows it
        for item in filter(None, split(r",(?=[A-Za-z_]\w*=)", self.get_arg("set") or "")):
            name, separator, value = item.partition('=')
            if (not name or not separator):
                raise CommandError(f"invalid option '{item}', expected NAME=value.")
            options[name] = value
        return (options)

    def _ask_options(self, declared: list | None, answers: dict) -> dict:
        # every field not already given with --set
        for option in declared or []:
            if (option["name"] in answers):
                continue
            question = f"{option['prompt']} [{option['default']}]: "
            if (self._rich):
                question = self._style.ask(
                    f"{option['prompt']} {self._style.dim(chr(91) + option['default'] + chr(93))}: "
                )
            try:
                value = input(question).strip()
            except EOFError:
                # nobody to answer (NUL passes for a terminal on Windows): keep the default values
                self._say()
                break
            if (value):
                answers[option["name"]] = value
        return (answers)

    def _open_procedure(self):
        procedure = self.get_arg("procedure")

        return (Procedure(procedure) if procedure else None)

    def _declared_options(self, spec: str, src: dict, procedure) -> list | None:
        if (procedure):
            return (self.wcr.get_procedure_options(spec, procedure.path, self._prefix()))
        return (self.wcr.get_package_options(src["proto"], src["url"], spec, self._prefix()))

    def _with_procedure(self, action):
        procedure = self._open_procedure()

        if (not procedure):
            return (action(None))
        with procedure:
            if (procedure.error):
                raise CommandError(procedure.error)
            return (action(procedure))

    def options_package(self) -> int:
        spec = self._required(1, "no package name provided.")

        return (self._with_procedure(lambda procedure: self._show_options(spec, procedure)))

    def _show_options(self, spec: str, procedure) -> int:
        src = {} if procedure else self._find_package(spec)[0][0]
        options = self._declared_options(spec, src, procedure)

        if (options is None):
            raise CommandError(f"cannot read the options of '{spec}'.")
        if (self._as_json()):
            self._say_json(options)
        elif (not options):
            self._say(f"{spec} has no install options.")
        else:
            self._say_table(
                ("OPTION", "TYPE", "DEFAULT", "DESCRIPTION"),
                [(option["name"], option["type"], option["default"], option["prompt"]) for option in options],
                f"Set them with {self._hint(f'install {spec} --set=NAME=value')}",
            )
        return (0)

    def _for_each_package(self, action) -> int:
        """action(spec) for every package: one that fails does not stop the others"""
        packages = self._packages()
        command = self._find_command() or ""
        failed = 0

        if (len(packages) == 1):
            return (action(packages[0]))
        for spec in packages:
            try:
                action(spec)
            except CommandError as e:
                self._fail(command, f"{spec}: {e}")
                failed += 1
        if (failed):
            raise CommandError(f"{failed} of {len(packages)} packages failed.")
        return (0)

    def install_package(self) -> int:
        answers = self._parse_set_option()

        if (len(self._packages()) > 1 and (answers or self.get_arg("procedure"))):
            raise CommandError("--set and --procedure are for one package at a time.")
        return (self._for_each_package(
            lambda spec: self._with_procedure(lambda procedure: self._install(spec, answers, procedure))))

    def _install_dependencies(self, spec: str):
        """--source: the dependencies found in the configured sources come from there,
        the library asks this source for the others."""
        only = self._only_source()

        if (not only):
            return
        meta = self.wcr.get_package_metadata(only["proto"], only["url"], spec)
        installed = {pkg["name"] for pkg in self.wcr.list_installed()}
        missing = [dep for dep in (meta["depends"] if meta else ()) if split("[:@#]", dep)[0] not in installed]

        self._hold_errors()
        found = [(self.wcr.find_package(dep), dep) for dep in missing]
        self._release_errors(show=False)
        for candidates, dep in found:
            if (candidates):
                self._install_from(candidates, dep)

    def _install(self, spec: str, answers: dict, procedure) -> int:
        self._install_dependencies(spec)
        candidates = self._find_package(spec)

        if (self._is_interactive()):
            answers = self._ask_options(self._declared_options(spec, candidates[0][0], procedure), answers)

        return (self._install_from(candidates, spec, answers, procedure))

    def _install_from(self, candidates: list, spec: str, answers: dict = None, procedure=None) -> int:
        for src, meta in candidates:
            name, start = f"{meta['name']} {meta['version']}", monotonic()
            if (not self._rich):
                self._say(f"{PROGRAM} install: installing {name} from {src['url']}...")
            with self._working(f"Installing {name}", meta["name"]):
                status = self.wcr.install_package(src["proto"], src["url"], spec, self._prefix(), answers,
                                                  procedure.path if procedure else None)
            if (status == 0):
                elapsed = monotonic() - start
                origin = f"from {src['url']}{f' in {human_time(elapsed)}' if elapsed >= 1 else ''}"
                self._succeed(
                    f"{PROGRAM} install: ok.", f"{self._style.bold(name)} installed {self._style.dim(origin)}"
                )
                self._announce_integrations(f"{meta['name']}:{meta['version']}")
                return (0)
        raise CommandError("failed from all sources.")

    def _announce_integrations(self, spec: str):
        kinds = {entry["kind"] for entry in self.wcr.list_integrations(spec)}

        if (kinds):
            details = self._style.dim(f"(details: {PROGRAM} integrations {spec})")
            self._say(f"  registered: {', '.join(sorted(kinds))} {details}")
        if (kinds & {"env", "path"}):
            self._say("  open a new terminal to use the new variables.")

    def uninstall_package(self) -> int:
        return (self._remove(self.wcr.uninstall_package, "uninstall"))

    def purge_package(self) -> int:
        return (self._remove(self.wcr.purge_package, "purge"))

    def _remove(self, action, name: str) -> int:
        def remove(spec: str) -> int:
            with self._working(f"Removing {spec}", spec):
                status = action(spec)
            if (status != 0):
                raise CommandError(f"cannot remove '{spec}'.")
            self._succeed(
                f"{PROGRAM} {name}: ok.",
                f"{self._style.bold(spec)} removed{' with its data' if name == 'purge' else ''}",
            )
            self._warn_dependents(split("[:@#]", spec)[0])
            return (0)

        orphans = len(self.wcr.list_orphans()[0])
        status = self._for_each_package(remove)
        orphans = len(self.wcr.list_orphans()[0]) - orphans
        if (orphans > 0):
            self._warn(f"{plural(orphans, 'package')} installed as dependencies and not needed any more, "
                       f"run '{PROGRAM} autoremove' to uninstall.")
        return (status)

    def _warn_dependents(self, name: str):
        if (any(pkg["name"] == name for pkg in self.wcr.list_installed())):
            return      # another version is still there
        dependents = sorted({pkg["name"] for pkg in self.wcr.list_dependents(name)})
        if (dependents):
            self._warn(f"'{name}' is still needed by {', '.join(dependents)}.")

    def remove_orphans(self) -> int:
        orphans, unknown = self.wcr.list_orphans()
        failed = 0

        if (unknown):
            names = ", ".join(f"{pkg['name']}:{pkg['version']}" for pkg in unknown)
            raise CommandError(f"the dependencies of {names} are not known, install them again first.")
        for pkg in orphans:
            spec = f"{pkg['name']}:{pkg['version']}"
            with self._working(f"Removing {spec}", spec):
                status = self.wcr.uninstall_package(spec)
            if (status != 0):
                self._fail("autoremove", f"cannot remove '{spec}'.")
                failed += 1
                continue
            self._succeed(f"{PROGRAM} autoremove: {spec} uninstalled.", f"{self._style.bold(spec)} removed")
        if (failed):
            raise CommandError(f"{failed} of {len(orphans)} packages failed.")
        if (not orphans):
            self._say("Nothing to remove.")
        return (0)

    def clean_cache(self) -> int:
        with self._working("Cleaning the cache"):
            size = self.wcr.clean_cache()

        if (size < 0):
            raise CommandError("cannot clean the cache.")
        self._succeed(f"{PROGRAM} clean: {size / 1_000_000:.1f} MB freed.", f"{size / 1_000_000:.1f} MB freed")
        return (0)

    def upgrade_packages(self) -> int:
        names = [item.value for item in self.argparser.arguments[1:]]
        installed = self.wcr.latest_installed()
        packages = [pkg for pkg in installed if not names or pkg["name"] in names]
        results = {"upgraded": 0, "up to date": 0, "not found": 0, "skipped": 0, "failed": 0}

        for name in names:
            if (not any(pkg["name"] == name for pkg in installed)):
                raise CommandError(f"'{name}' is not installed.")
        if (not packages):
            self._say("No packages installed.")
            return (0)

        self._sources()
        for index, pkg in enumerate(packages, 1):
            result = self._upgrade(pkg, f"[{index}/{len(packages)}] " if len(packages) > 1 else "")
            # installed from the hub, or from a source removed since: it stays as it is
            results["skipped" if result == "not found" and not names else result] += 1
        self._sum_up(results)
        return (1 if results["failed"] or results["not found"] else 0)

    def _sum_up(self, results: dict):
        if (not self._rich):
            self._say(f"\n{', '.join(f'{count} {result}' for result, count in results.items())}.")
            return
        if (results["up to date"] == sum(results.values())):
            self._say(self._style.ok("Everything is up to date."))
            return
        self._say(f"\n{', '.join(f'{count} {result}' for result, count in results.items() if count)}.")

    def _upgrade(self, pkg: dict, progress: str = "") -> str:
        upgraded_to = None

        def announce(version: str):
            nonlocal upgraded_to
            upgraded_to = version
            self._release_errors(show=False)
            if (self._rich):
                self._live.set_text(
                    f"{progress}Upgrading {pkg['name']} {pkg['version']} {self._style.glyphs['arrow']} {version}"
                )
            else:
                self._say(f"  {pkg['name']} {pkg['version']} -> {version}")

        # a source without the package is an error only when no other one has it
        self._hold_errors()
        with self._working(f"{progress}Checking {pkg['name']}", pkg["name"]):
            result = self.wcr.upgrade_package(pkg, announce)
        self._release_errors(show=False)

        if (result == "up to date"):
            if (self._rich):
                self._say(self._style.dim(f"  {pkg['name']} {pkg['version']} is up to date"))
            else:
                self._say(f"  {pkg['name']} {pkg['version']} is up to date.")
            return (result)
        if (result == "upgraded"):
            if (self._rich):
                self._say(
                    self._style.ok(
                        f"{self._style.bold(pkg['name'])} {pkg['version']} {self._style.glyphs['arrow']} {upgraded_to}"
                    )
                )
        elif (result == "not found"):
            self._warn(f"{pkg['name']} {pkg['version']} is not offered by the configured sources.")
        else:
            self._fail("upgrade", f"failed to upgrade '{pkg['name']}'.")
        return (result)

    def list_packages(self) -> int:
        packages = self.wcr.list_installed()

        if (self._as_json()):
            self._say_json(packages)
            return (0)
        if (not packages):
            self._say("No packages installed.")
            return (0)
        self._say_table(
            ("NAME", "VERSION", ""),
            [
                (pkg["name"], pkg["version"], self._style.dim("(dependency)") if pkg["is_dependency"] else "")
                for pkg in packages
            ],
            f"{plural(len(packages), 'package')} installed.",
        )
        return (0)

    def list_outdated(self) -> int:
        packages = []

        self._hold_errors()
        with self._working("Looking for new versions"):
            for pkg in self.wcr.latest_installed():
                newer = self.wcr.find_newer(pkg)
                if (newer):
                    packages.append({**pkg, "available": newer[0][1]["version"]})
        self._release_errors(show=False)

        if (self._as_json()):
            self._say_json(packages)
            return (0)
        if (not packages):
            self._say(self._style.ok("Everything is up to date."))
            return (0)
        self._say_table(("NAME", "INSTALLED", "AVAILABLE"),
                        [(pkg["name"], pkg["version"], self._style.green(pkg["available"])) for pkg in packages],
                        f"Run {self._hint('upgrade')} to install the new versions.")
        return (0)

    def list_integrations(self) -> int:
        entries = self.wcr.list_integrations(self._argument(1))

        if (self._as_json()):
            self._say_json(entries)
            return (0)
        if (not entries):
            self._say("Nothing registered in the system.")
            return (0)
        self._say_table(("PACKAGE", "VERSION", "KIND", "DETAILS"), [
            (entry["package"], entry["version"], entry["kind"],
             " ".join(value for key, value in entry.items() if key not in ("package", "version", "kind")))
            for entry in entries
        ])
        return (0)

    def search_packages(self) -> int:
        query = self._argument(1) or ""
        packages = self.wcr.search_available(query)

        if (self._as_json()):
            self._say_json(packages)
            return (0)
        if (not packages):
            wanted = f" for {query!r}" if query else ""
            self._say(f"No packages found{wanted} (run {self._hint('update')} to refresh the lists).")
            return (0)
        installed = {pkg["name"]: pkg["version"] for pkg in self.wcr.latest_installed()}
        self._say_table(
            ("NAME", "VERSION", ""),
            [
                (
                    pkg["name"],
                    pkg["version"],
                    self._style.green(f"installed: {installed[pkg['name']]}") if pkg["name"] in installed else "",
                )
                for pkg in packages
            ],
            f"{plural(len(packages), 'package')} available.",
        )
        return (0)

    def info_package(self) -> int:
        spec = self._required(1, "no package name provided.")

        if (any(separator in spec for separator in ":@#")):
            return (self._show_metadata(spec))
        return (self._show_variants(spec))

    def _show_variants(self, package_name: str) -> int:
        variants = []
        sources = self._sources()

        self._hold_errors()
        with self._working(f"Looking for {package_name}"):
            for src in sources:
                for variant in self.wcr.list_package_variants(src["proto"], src["url"], package_name):
                    if (variant not in variants):
                        variants.append(variant)
        self._release_errors(show=not variants)

        if (self._as_json()):
            self._say_json(variants)
            return (0 if variants else 1)
        if (not variants):
            raise CommandError(f"no variants found for '{package_name}'.")

        self._say_table(("VERSION", "ARCH", "MACHINE"),
                        [(variant["version"], variant["arch"], variant["machine"]) for variant in variants],
                        f"{plural(len(variants), 'variant')} of {package_name}. "
                        f"Details: {self._hint(f'info {package_name}:' + variants[0]['version'])}")
        return (0)

    def _show_metadata(self, spec: str) -> int:
        src, meta = self._find_package(spec)[0]

        if (self._as_json()):
            self._say_json(meta)
            return (0)
        self._say(self._style.fields((
            ("Package", self._style.bold(meta["name"])), ("Version", meta["version"]), ("Arch", meta["arch"]),
            ("Machine", meta["machine"]), ("Description", meta["description"]),
            ("Depends", ', '.join(meta["depends"])), ("Size", human_size(meta["size"]) if meta["size"] else ""),
            ("SHA256", meta["SHA256"]), ("MD5", meta["MD5sum"]), ("Location", meta["address"]), ("Source", src["url"])
        )))
        return (0)

    def check_package(self) -> int:
        spec = self._argument(1)

        return (self._check_archive(spec) if spec else self._check_lists())

    def _check_lists(self) -> int:
        states = {
            CHECK_OK: "up to date",
            CHECK_MISMATCH: f"outdated, run '{PROGRAM} update'",
            CHECK_UNKNOWN: f"never fetched, run '{PROGRAM} update'"
        }
        status = 0
        col = 16

        for src in self._sources():
            with self._working(f"Checking {src['url']}"):
                result = self.wcr.check_package_list(src["proto"], src["url"])
            if (self._rich):
                status |= self._show_check(src["url"], result, states)
                continue
            self._say(f"\n  {'Source:'.ljust(col)}{src['url']}")
            if (result is None):
                self._say(f"  {'Status:'.ljust(col)}unreachable")
                status = 1
                continue
            self._say(f"  {'Expected:'.ljust(col)}{result['expected']}")
            self._say(f"  {'Cached:'.ljust(col)}{result['actual'] or '-'}")
            self._say(f"  {'Status:'.ljust(col)}{states[result['match']]}")
            if (result["match"] != CHECK_OK):
                status = 1
        if (not self._rich):
            self._say()
        return (status)

    def _show_check(self, name: str, result: dict, states: dict) -> int:
        """a list or an archive compared with its source"""
        if (result is None):
            reasons, self._details = self._details, []
            self._say(self._style.error(self._unreachable(f"{name}  unreachable", reasons)))
            return (1)
        show = {CHECK_OK: self._style.ok, CHECK_MISMATCH: self._style.error, CHECK_UNKNOWN: self._style.warning}[
            result["match"]
        ]

        self._say(show(f"{self._style.bold(name)}  {states[result['match']]}"))
        self._say(self._style.fields((("Expected", result["expected"]), ("Actual", result["actual"])), indent="    "))
        return (0 if result["match"] == CHECK_OK else 1)

    def _check_archive(self, spec: str) -> int:
        if (':' not in spec):
            # the installed version is the one to check, not the latest of the source
            for pkg in self.wcr.latest_installed():
                if (pkg["name"] == spec):
                    spec = f"{spec}:{pkg['version']}"

        src = self._find_package(spec)[0][0]
        with self._working(f"Checking {spec}"):
            result = self.wcr.verify_cached_package(src["proto"], src["url"], spec)
        col = 16

        if (result is None):
            raise CommandError(f"cannot verify '{spec}'.")
        if (self.has_opt("json")):
            self._say_json({"package": spec, **result})
            return (0 if result["match"] == CHECK_OK else 1)
        if (self._rich):
            return self._show_check(
                spec, result, {CHECK_OK: "OK", CHECK_MISMATCH: "MISMATCH", CHECK_UNKNOWN: "NOT IN CACHE"}
            )
        self._say(f"\n  {'Package:'.ljust(col)}{spec}")
        self._say(f"  {'Expected:'.ljust(col)}{result['expected']}")
        if (result["match"] == CHECK_UNKNOWN):
            self._say(f"  {'Status:'.ljust(col)}NOT IN CACHE\n")
            return (1)
        self._say(f"  {'Actual:'.ljust(col)}{result['actual']}")
        self._say(f"  {'Status:'.ljust(col)}{'OK' if result['match'] == CHECK_OK else 'MISMATCH'}\n")
        return (0 if result["match"] == CHECK_OK else 1)

    def download_file(self) -> int:
        url = self._required(1, "no address provided.")
        folder = abspath(expanduser(self._argument(2) or "."))

        with self._working(f"Downloading {url}"):
            status = self.wcr.download_package(url, folder)
        if (status != 0):
            raise CommandError(f"cannot download {url}.")
        self._succeed(f"{PROGRAM} download: saved in {folder}.", f"{basename(url)} saved in {folder}")
        return (0)

    # ── Community hub ──

    def register_user(self) -> int:
        from getpass import getpass

        username = input("Username: ")
        email = input("Email: ")
        password = getpass("Password: ")
        if (password != getpass("Confirm password: ")):
            raise CommandError("passwords do not match.")

        try:
            user = api_client.register(username, email, password, input("Full name (optional): ") or None)
        except RuntimeError as e:
            raise CommandError(f"{e}") from e
        self._succeed(
            f"{PROGRAM} register: account created ({user['username']}).",
            f"Account created, welcome {user['username']}.",
        )
        return (0)

    def login_user(self) -> int:
        from getpass import getpass

        email = input("Email: ")
        try:
            api_client.login(email, getpass("Password: "))
        except RuntimeError as e:
            raise CommandError(f"{e}") from e
        self._succeed(f"{PROGRAM} login: ok.", f"Logged in as {email}.")
        return (0)

    # ── Lifecycle ──

    def _save_config(self):
        if (self.wcr.save(CONFIG_PATH) != 0):
            raise CommandError(f"cannot write {CONFIG_PATH}.")

    def _load_state(self) -> WCRState:
        state = WCRState.load(CONFIG_PATH)

        if (state is not None):
            return (state)
        if (isfile(expanduser(CONFIG_PATH))):
            raise CommandError(
                f"cannot read {CONFIG_PATH}: fix it, or delete it to start from the default configuration."
            )
        state = WCRState()
        for proto, url in DEFAULT_SOURCES:
            state.add_source(proto, url)
        return (state)

    def run(self) -> int:
        if (self.has_opt("version")):
            self._say(f"{PROGRAM} {get_version()}")
            return (0)
        if (self.has_opt("help") or self._argument(0) == "help"):
            return (self.show_help())

        command = self._find_command()
        if (not command):
            word = self._argument(0)
            close = get_close_matches(word or "", CLI.COMMANDS, 1)
            message = (f"{PROGRAM}: {f'unknown command {word!r}' if word else 'no command'} (use -h for help)."
                       f"{f' Did you mean {close[0]!r}?' if close else ''}")
            self._complain(self._style.error(message) if self._rich else message)
            return (1)

        try:
            self._check_argument_count(command)
            self.wcr = self._load_state()
            self.wcr.set_event_callback(self._on_event)
            return (getattr(self, CLI.COMMANDS[command][-1])())
        except CommandError as e:
            self._fail(command, e)
            return (1)
        except EOFError:
            self._fail(command, "input closed.")
            return (1)
        finally:
            # the command found another way, but something is wrong with a source
            for detail in self._details:
                self._complain(self._style.warning(detail))

    def _interrupt(self, _, frame):
        """The library stops at once, even in the middle of a download, and undoes what was begun."""
        # a PyInstaller executable passes on the Ctrl+C that the terminal has already sent: it comes twice
        if (self._interrupted):
            return
        if (self.wcr):
            cancel()
        self._interrupted = True
        self._live.set_text("Stopping")
        # an exception would be lost on its way through the library: WCRState raises it afterwards
        if (not in_library_callback(frame)):
            raise KeyboardInterrupt()

    def say_interrupted(self):
        # the second Ctrl+C may come while Python ends, when only "ignored" is still respected
        signal(SIGINT, SIG_IGN)
        signal(SIGTERM, SIG_IGN)
        self._complain(self._style.error("Interrupted.") if self._rich else f"{PROGRAM}: interrupted.")

    def close(self):
        self._live.stop()
        if (self.wcr):
            self.wcr.close()
            self.wcr = None
