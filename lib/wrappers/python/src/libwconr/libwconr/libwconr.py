import os
import re
import sys
from ctypes import (
    CFUNCTYPE,
    POINTER,
    Structure,
    c_char_p,
    c_int,
    c_size_t,
    c_ubyte,
    c_void_p,
    cast,
    create_string_buffer,
    pointer,
)
from enum import Enum
from functools import cmp_to_key

from ._libwconr import *


class wcr_event_type(Enum):
    WCR_EVENT_DEBUG = 0
    WCR_EVENT_INFO = 1
    WCR_EVENT_WARNING = 2
    WCR_EVENT_ERROR = 3
    WCR_EVENT_PROGRESS = 4

class wcr_event(Structure):
    _fields_ = [
        ("type", c_int),
        ("message", c_char_p),
        ("bytes_done", c_size_t),
        ("bytes_total", c_size_t)
    ]

wcr_event_callback_t = CFUNCTYPE(None, POINTER(wcr_event), c_void_p)

_MAPPER = Mapper()

def init():
    _MAPPER.init_mapper()

# what protects a source, see wcr_source_auth_s in libwconr.h
SOURCE_SETTINGS = tuple(field[0] for field in wcr_source_auth_s._fields_)

# written by the library next to an installed package: one line per change made to
# the system, tab separated fields (see lib/libwconr/include/integration.h)
INTEGRATION_JOURNAL = ".INTEGRATION"
# written there too: one specifier per line (see lib/libwconr/include/pkg_registry.h)
DEPENDS_FILE = ".DEPENDS"
_INTEGRATION_FIELDS = {
    "env": ("name", "value"),
    "path": ("path",),
    "registry": ("key", "name", "type", "value"),
    "shortcut": ("path",),
    "service": ("name",),
    "watch": ("path", "command"),
    "launcher": ("path",)
}

def _unescape_field(field: str) -> str:
    result = []
    chars = iter(field)

    for char in chars:
        if (char == '\\'):
            char = next(chars, '')
            char = {'t': '\t', 'n': '\n', 'r': '\r'}.get(char, char)
        result.append(char)
    return (''.join(result))

def _read_journal(path: str) -> list:
    entries: list = []

    if (not os.path.isfile(path)):
        return (entries)
    with open(path, encoding="utf-8", errors="replace", newline='\n') as fp:
        for line in fp:
            kind, *fields = line.rstrip('\r\n').split('\t')
            if (kind in _INTEGRATION_FIELDS):
                values = zip(_INTEGRATION_FIELDS[kind], map(_unescape_field, fields), strict=False)
                entries.append({"kind": kind, **dict(values)})
    return (entries)

def _name_of(package_spec: str) -> str:
    return (re.split("[:@#]", package_spec)[0])

def version_compare(a: str, b: str) -> int:
    """< 0 if a is older than b, 0 if equal, > 0 if newer (1.10.0 > 1.9.0 > 1.9.0-rc1)."""
    return (int(_MAPPER.call_function("wcr_version_compare", a.encode('utf-8'), b.encode('utf-8'))))

_LIBRARY_CALLBACK_CODE: dict = {}

class _Cancellation:
    requested: bool = False

def cancel():
    """Stops the running operation of the library and refuses the next ones: what an install began
    is undone, then its method raises KeyboardInterrupt. Meant for a program that is about to end."""
    _Cancellation.requested = True
    _MAPPER.call_function("wcr_cancel")

def in_library_callback(frame) -> bool:
    """True if this frame (of a signal handler) runs above the library: an exception would be lost."""
    while (frame):
        if (frame.f_code is _LIBRARY_CALLBACK_CODE.get("code")):
            return (True)
        frame = frame.f_back
    return (False)

def restore_library_path():
    """A PyInstaller executable adds its own folder to LD_LIBRARY_PATH: the programs started by
    packages (sh, systemctl...) must get back the one of the user, or they load our libraries."""
    for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = os.environ.pop(f"{name}_ORIG", None)
        if (original is not None):
            os.environ[name] = original
        elif (hasattr(sys, "_MEIPASS")):
            os.environ.pop(name, None)

class WCRState:
    def __init__(self, _raw_ptr=None) -> None:
        self._event_cb_ref = None
        if _raw_ptr is not None:
            self._cstate = _raw_ptr
        else:
            self._cstate = _MAPPER.call_function("new_state")

    def _call(self, name: str, *args):
        result = _MAPPER.call_function(name, *args)

        # an exception cannot cross the library: it stops by itself, then the command ends here
        if (_Cancellation.requested):
            raise KeyboardInterrupt()
        return (result)

    def get_cache_path(self):
        return (self._cstate.contents.cache_path.decode("utf-8"))

    @classmethod
    def load(cls, filepath: str):
        path = os.path.expanduser(filepath)
        ptr = _MAPPER.call_function("load_state", path.encode('utf-8'))
        if not ptr:
            return None
        return cls(_raw_ptr=ptr)

    def save(self, filepath: str) -> int:
        path = os.path.expanduser(filepath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        return int(self._call("write_state", self._cstate, path.encode('utf-8')))

    def add_source(self, proto: int, url: str) -> int:
        return int(self._call("wcr_state_add_source", self._cstate, proto, url.encode('utf-8')))

    def remove_source(self, url: str) -> int:
        return int(self._call("wcr_state_remove_source", self._cstate, url.encode('utf-8')))

    def get_sources(self) -> list:
        state = self._cstate.contents
        result = []
        for i in range(state.sources_count):
            src = state.sources[i].contents
            entry = {"url": src.url.decode('utf-8'), "proto": src.proto}
            for name in SOURCE_SETTINGS:
                value = getattr(src, name)
                if value:
                    entry[name] = value.decode('utf-8')
            result.append(entry)
        return result

    def download_package(self, url: str, folder: str) -> int:
        return int(self._call("download_package", url.encode('utf-8'), folder.encode('utf-8')))

    def source_set_auth(self, index: int, access_key: str = None, server_pubkey_path: str = None) -> int:
        ak = access_key.encode('utf-8') if access_key else None
        pk = server_pubkey_path.encode('utf-8') if server_pubkey_path else None
        return int(self._call("wcr_source_set_auth", self._cstate, index, ak, pk))

    def source_configure(self, index: int, **settings) -> int:
        """Changes the given SOURCE_SETTINGS of a source, None or "" removes one. The others stay."""
        unknown = set(settings) - set(SOURCE_SETTINGS)

        if (unknown):
            raise TypeError(f"unknown source setting: {', '.join(sorted(unknown))}")
        current = {**self.get_sources()[index], **settings}
        auth = wcr_source_auth_s(
            **{name: (current.get(name) or "").encode('utf-8') or None for name in SOURCE_SETTINGS}
        )
        return int(self._call("wcr_source_configure", self._cstate, index, pointer(auth)))

    def sync_package_list(self, proto: int, source_uri: str) -> int:
        return int(self._call("sync_package_list", self._cstate, proto, source_uri.encode('utf-8')))

    def install_package(
        self,
        proto: int,
        source_uri: str,
        package_name: str,
        prefix: str = None,
        options: dict = None,
        procedure: str = None,
        replace_version: str = None,
    ) -> int:
        opts = wcr_install_opts_s()
        entries = [f"{key}={value}".encode() for key, value in (options or {}).items()]
        values = (c_char_p * max(len(entries), 1))(*entries)

        opts.prefix = prefix.encode('utf-8') if prefix else None
        opts.option_values = cast(values, POINTER(c_char_p))
        opts.option_values_count = len(entries)
        opts.procedure = procedure.encode('utf-8') if procedure else None
        opts.replace_version = replace_version.encode('utf-8') if replace_version else None
        return int(
            self._call(
                "install_package_opts",
                self._cstate,
                proto,
                source_uri.encode('utf-8'),
                package_name.encode('utf-8'),
                pointer(opts),
            )
        )

    def get_package_options(self, proto: int, source_uri: str, package_name: str, prefix: str = None) -> list | None:
        out = POINTER(wcr_pkg_option_s)()
        count = c_size_t(0)
        rc = int(self._call("get_package_options", self._cstate, proto,
                                             source_uri.encode('utf-8'), package_name.encode('utf-8'),
                                             prefix.encode('utf-8') if prefix else None,
                                             pointer(out), pointer(count)))
        return self._collect_options(rc, out, count)

    def get_procedure_options(self, package_name: str, procedure: str, prefix: str = None) -> list | None:
        out = POINTER(wcr_pkg_option_s)()
        count = c_size_t(0)
        rc = int(self._call("get_procedure_options", self._cstate,
                                             package_name.encode('utf-8'), procedure.encode('utf-8'),
                                             prefix.encode('utf-8') if prefix else None,
                                             pointer(out), pointer(count)))
        return self._collect_options(rc, out, count)

    def _collect_options(self, rc: int, out, count) -> list | None:
        if (rc != 0):
            return None

        def _ds(v):
            return v.decode('utf-8', errors='replace') if v else ""

        result = []
        for i in range(count.value):
            result.append({
                "name": _ds(out[i].name),
                "type": _ds(out[i].type),
                "prompt": _ds(out[i].prompt),
                "default": _ds(out[i].default_value)
            })
        if (count.value > 0):
            self._call("free_package_options", out, count)
        return result

    def uninstall_package(self, package_name: str) -> int:
        return int(self._call("uninstall_package", self._cstate, package_name.encode('utf-8')))

    def purge_package(self, package_name: str) -> int:
        """uninstall, then run the purge steps of the package (user data)."""
        return int(self._call("purge_package", self._cstate, package_name.encode('utf-8')))

    def find_package(self, package_spec: str) -> list:
        """[(source, metadata)] for every source offering the package, most recent version first."""
        found: list = []

        for src in self.get_sources():
            meta = self.get_package_metadata(src['proto'], src['url'], package_spec)
            if (meta):
                found.append((src, meta))

        def newest_first(a: tuple, b: tuple) -> int:
            return (version_compare(b[1]["version"], a[1]["version"]))

        return (sorted(found, key=cmp_to_key(newest_first)))

    def latest_installed(self) -> list:
        """list_installed, keeping only the most recent version of each package."""
        latest: dict = {}

        for pkg in self.list_installed():
            known = latest.get(pkg["name"])
            if (known is None or version_compare(pkg["version"], known["version"]) > 0):
                latest[pkg["name"]] = pkg
        return (list(latest.values()))

    def find_newer(self, pkg: dict) -> list:
        """find_package, limited to the versions more recent than the installed one."""
        return ([(src, meta) for src, meta in self.find_package(pkg["name"])
                 if version_compare(meta["version"], pkg["version"]) > 0])

    def upgrade_package(self, pkg: dict, on_upgrade=None) -> str:
        """Replaces an installed package (entry of list_installed) by the most recent version of the
        sources, trying the next source on failure. on_upgrade(version) is called before each try.
        Returns "upgraded", "up to date", "not found" or "failed"."""
        found = self.find_package(pkg["name"])
        newer = [(src, meta) for src, meta in found if version_compare(meta["version"], pkg["version"]) > 0]

        if (not newer):
            return ("up to date" if found else "not found")
        for src, meta in newer:
            if (on_upgrade):
                on_upgrade(meta["version"])
            if (self.install_package(src["proto"], src["url"], pkg["name"], replace_version=pkg["version"]) == 0):
                return ("upgraded")
        return ("failed")

    def clean_cache(self) -> int:
        """Deletes the downloaded archives, installed packages do not need them any more.
        Returns the bytes freed, -1 on failure."""
        size = c_size_t(0)

        return (size.value if int(self._call("clean_cache", self._cstate, pointer(size))) == 0 else -1)

    def _package_file(self, pkg: dict, name: str) -> str:
        return (os.path.join(self.get_cache_path(), "packages", f"{pkg['name']}@{pkg['version']}", name))

    def get_depends(self, pkg: dict) -> list | None:
        """Dependencies of an installed package (entry of list_installed), None if they are not
        known: it was installed by a version that did not keep them."""
        try:
            with open(self._package_file(pkg, DEPENDS_FILE), encoding="utf-8", errors="replace") as fp:
                return (fp.read().split())
        except OSError:
            return (None)

    def list_dependents(self, package_name: str) -> list:
        """Installed packages that need this one."""
        return ([pkg for pkg in self.list_installed() if pkg["name"] != package_name
                 and package_name in map(_name_of, self.get_depends(pkg) or [])])

    def list_orphans(self) -> tuple:
        """(orphans, unknown): the packages installed as dependencies that nothing needs any more, and
        those whose dependencies are not known. As long as there are some, nothing is an orphan."""
        packages = self.list_installed()
        depends = {f"{pkg['name']}:{pkg['version']}": self.get_depends(pkg) for pkg in packages}
        unknown = [pkg for pkg in packages if depends[f"{pkg['name']}:{pkg['version']}"] is None]
        needed = {pkg["name"] for pkg in packages if not pkg["is_dependency"]}
        pending = list(needed)

        if (unknown):
            return ([], unknown)
        while (pending):
            name = pending.pop()
            for pkg in packages:
                if (pkg["name"] != name):
                    continue
                for dependency in map(_name_of, depends[f"{name}:{pkg['version']}"] or ()):
                    if (dependency not in needed):
                        needed.add(dependency)
                        pending.append(dependency)
        return ([pkg for pkg in packages if pkg["name"] not in needed], [])

    def list_integrations(self, package_name: str = None) -> list:
        """What installed packages registered in the system: variables, PATH, registry values,
        shortcuts, services, watched folders and versioned commands."""
        result = []

        for pkg in self.list_installed():
            if (package_name not in (None, pkg["name"], f"{pkg['name']}:{pkg['version']}")):
                continue
            for entry in _read_journal(self._package_file(pkg, INTEGRATION_JOURNAL)):
                result.append({"package": pkg["name"], "version": pkg["version"], **entry})
        return (result)

    def get_package_metadata(self, proto: int, source_uri: str, package_spec: str) -> dict | None:
        meta = wcr_pkg_metadata_s()
        rc = int(self._call("get_package_metadata", self._cstate, proto,
                                             source_uri.encode('utf-8'), package_spec.encode('utf-8'),
                                             pointer(meta)))
        if (rc != 0):
            return None

        def _ds(v):
            return v.decode('utf-8', errors='replace') if v else ""

        deps = []
        for i in range(meta.depends_count):
            if (meta.depends[i]):
                deps.append(meta.depends[i].decode('utf-8', errors='replace'))

        result = {
            "name": _ds(meta.name),
            "version": _ds(meta.version),
            "arch": _ds(meta.arch),
            "machine": _ds(meta.machine),
            "description": _ds(meta.description),
            "address": _ds(meta.address),
            "SHA256": _ds(meta.sha256),
            "MD5sum": _ds(meta.md5),
            "depends": deps,
            "size": meta.size,
            "added_at": meta.added_at
        }

        self._call("free_package_metadata", pointer(meta))
        return result

    def list_package_variants(self, proto: int, source_uri: str, package_name: str) -> list:
        out = POINTER(wcr_pkg_variant_s)()
        count = c_size_t(0)
        rc = int(self._call("list_package_variants", self._cstate, proto,
                                             source_uri.encode('utf-8'), package_name.encode('utf-8'),
                                             pointer(out), pointer(count)))
        if (rc != 0):
            return []
        result = []
        for i in range(count.value):
            ver = out[i].version.decode('utf-8', errors='replace') if out[i].version else ""
            arch = out[i].arch.decode('utf-8', errors='replace') if out[i].arch else ""
            mach = out[i].machine.decode('utf-8', errors='replace') if out[i].machine else ""
            result.append({"version": ver, "arch": arch, "machine": mach})
        if (count.value > 0):
            self._call("free_variant_list", out, count)
        return result

    def search_available(self, query: str = "") -> list:
        out = POINTER(wcr_available_pkg_s)()
        count = c_size_t(0)
        q = query.encode('utf-8') if query else None
        rc = int(self._call("search_available", self._cstate, q, pointer(out), pointer(count)))
        if (rc != 0):
            return []
        result = []
        for i in range(count.value):
            name = out[i].name.decode('utf-8', errors='replace') if out[i].name else ""
            version = out[i].version.decode('utf-8', errors='replace') if out[i].version else ""
            result.append({"name": name, "version": version})
        if (count.value > 0):
            self._call("free_available_list", out, count)
        return result

    def verify_cached_package(self, proto: int, source_uri: str, package_spec: str) -> dict | None:
        check = wcr_hash_check_s()
        rc = int(self._call("verify_cached_package", self._cstate, proto,
                                             source_uri.encode('utf-8'), package_spec.encode('utf-8'),
                                             pointer(check)))
        return self._collect_check(rc, check)

    def check_package_list(self, proto: int, source_uri: str) -> dict | None:
        """Compares the cached package list of a source with the current one.
        match: 1 up to date, 0 outdated, -1 never fetched; None if the source cannot be reached."""
        check = wcr_hash_check_s()
        rc = int(self._call("check_package_list", self._cstate, proto,
                                             source_uri.encode('utf-8'), pointer(check)))
        return self._collect_check(rc, check)

    def _collect_check(self, rc: int, check) -> dict | None:
        if (rc != 0):
            return None

        def _ds(v):
            return v.decode('utf-8', errors='replace') if v else ""

        result = {
            "expected": _ds(check.expected),
            "actual": _ds(check.actual),
            "match": check.match
        }

        self._call("free_hash_check", pointer(check))
        return result

    def list_installed(self) -> list:
        out = POINTER(wcr_installed_pkg_s)()
        count = c_size_t(0)
        rc = int(self._call("list_installed", self._cstate, pointer(out), pointer(count)))
        if (rc != 0):
            return []
        result = []
        for i in range(count.value):
            name = out[i].name.decode('utf-8', errors='replace') if out[i].name else ""
            version = out[i].version.decode('utf-8', errors='replace') if out[i].version else ""
            result.append({"name": name, "version": version, "is_dependency": bool(out[i].is_dependency)})
        if (count.value > 0):
            self._call("free_installed_list", out, count)
        return result

    def set_event_callback(self, callback):
        def _c_callback(event_ptr, user_data):
            if (_Cancellation.requested):
                return
            ev = event_ptr.contents
            msg = ev.message.decode('utf-8', errors='replace') if ev.message else ""
            callback(wcr_event_type(ev.type), msg, ev.bytes_done, ev.bytes_total)

        _LIBRARY_CALLBACK_CODE["code"] = _c_callback.__code__
        self._event_cb_ref = wcr_event_callback_t(_c_callback)
        self._call("wcr_set_event_callback", self._cstate, self._event_cb_ref, None)

    def close(self):
        if (not self._cstate):
            return
        _MAPPER.call_function("close_state", self._cstate)
        self._cstate = None
        self._event_cb_ref = None

    def __del__(self):
        self.close()
