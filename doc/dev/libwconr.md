# The library

`libwconr` does the work of `wcr`. You can use it from C or Python to install packages from your
own program.

- [Python](#python)
- [C](#c)
- [Functions](#functions)
- [Events](#events)
- [Files](#files)
- [Other languages](#other-languages)

## Python

```bash
pip install libwconr
```

The module needs the native library. Give its folder with `add_dll_registry_path`, or put it in a
folder of your `PATH`.

```python
from libwconr import add_dll_registry_path, libwconr

add_dll_registry_path("dist/linux-amd64/lib")
libwconr.init()

HTTP, WCR = 0, 1

state = libwconr.WCRState()
state.set_event_callback(lambda kind, message, done, total: print(kind.name, message))

for source in state.get_sources():          # the two default ones
    state.remove_source(source["url"])
state.add_source(HTTP, "http://localhost:8080")

if state.sync_package_list(HTTP, "http://localhost:8080") != 0:
    raise SystemExit("the source does not answer")

for package in state.search_available("demo"):
    print(package["name"], package["version"])

for source, package in state.find_package("wizard_demo")[:1]:
    code = state.install_package(source["proto"], source["url"], "wizard_demo",
                                 prefix="/tmp/demo", options={"BIN_MODE": "0700"})
    print("installed" if code == 0 else "failed", package["version"])

print(state.list_installed())
state.close()
```

To use the sources and the packages of the user, replace `WCRState()` with
`WCRState.load("~/.config/wcr/config")`. It returns `None` if the file does not exist.

## C

```c
#include <stdio.h>
#include "libwconr.h"

#define SOURCE "http://localhost:8080"

static void on_event(const wcr_event *event, void *user_data)
{
    (void)user_data;
    if (event->type != WCR_EVENT_PROGRESS && event->message)
        fprintf(stderr, "%s\n", event->message);
}

int main(void)
{
    wcr_state *state = new_state();
    wcr_install_opts options = { .prefix = "/tmp/demo" };
    wcr_available_pkg *packages = NULL;
    size_t count = 0;
    int code = 1;

    if (!state)
        return 1;
    wcr_set_event_callback(state, on_event, NULL);

    if (sync_package_list(state, PROT_HTTP, SOURCE) == 0
        && search_available(state, "demo", &packages, &count) == 0) {
        for (size_t i = 0; i < count; i++)
            printf("%s %s\n", packages[i].name, packages[i].version);
        free_available_list(packages, count);
        code = install_package_opts(state, PROT_HTTP, SOURCE, "wizard_demo", &options);
    }
    close_state(state);
    return code == 0 ? 0 : 1;
}
```

```bash
gcc example.c -Ilib/libwconr/include -Ldist/linux-amd64/lib -lwconr \
    -Wl,-rpath,"$PWD/dist/linux-amd64/lib" -o example
```

The library reads the instructions of the procedures in `assets/wizard`. It knows where they were
when it was built. If you ship it with your program, ship this folder too and give its path in
the `WCR_ASSETS_PATH` environment variable.

## Functions

They are declared in `lib/libwconr/include/libwconr.h`. Most return `0` for a success. The Python
method has the same name, unless noted.

| Function | Role | Python |
|----------|------|--------|
| `new_state`, `close_state` | Create and free a state | `WCRState()`, `close()` |
| `load_state`, `write_state` | Read and write the configuration | `load`, `save` |
| `wcr_state_add_source`, `wcr_state_remove_source` | Change the sources | `add_source`, `remove_source` |
| `wcr_source_configure` | Access key, user name, certificates and public key of a source | `source_configure` |
| `wcr_source_set_auth` | Access key and public key only | `source_set_auth` |
| `sync_package_list` | Download the list of a source | |
| `check_package_list` | Compare the list with its source | |
| `search_available` | Search the downloaded lists | |
| `list_package_variants` | Builds of a package | |
| `get_package_metadata` | Description of a build | |
| `get_package_options`, `get_procedure_options` | Questions of a package or a procedure | |
| `install_package`, `install_package_opts` | Install | `install_package` |
| `uninstall_package`, `purge_package` | Remove | |
| `list_installed` | Installed packages | |
| `clean_cache` | Delete the downloaded archives, returns the bytes freed | |
| `wcr_cancel`, `wcr_is_cancelled` | Stop the running operation, from a signal handler or another thread | `cancel` |
| `verify_cached_package` | Compare an archive with its checksum | |
| `wcr_version_compare` | Compare two versions | `version_compare` |

Python adds `find_package`, `find_newer`, `latest_installed`, `upgrade_package`,
`list_integrations`, `get_depends`, `list_dependents` and `list_orphans`.

- A package is written `name[:version][@architecture][#system]`.
- To upgrade, give the installed version in `replace_version`: the prefix and the answers are kept.
- Free each list with the function next to it in the header (`free_available_list`...).
- Use one state per thread.
- The functions that change the packages or the lists hold a lock on the cache folder, so that several
  programs can run at once. They wait up to ten minutes for each other.
- `wcr_cancel` is final: what was begun is undone, and the next operations are refused.

## Events

| Type | Content |
|------|---------|
| `DEBUG`, `INFO`, `WARNING`, `ERROR` | `message` |
| `PROGRESS` | `message` (name of the file), `bytes_done`, `bytes_total` (0 if unknown) |

The library prints nothing. Without a callback, you only get the return code. The text belongs to
the library: copy it if you keep it.

## Files

In the cache folder (`~/.cache/wcr`, or `%LOCALAPPDATA%\cache\wcr`):

| File | Content |
|------|---------|
| `lists/<source>.list`, `.hash` | List of a source and its checksum |
| `*.tar.gz` | Downloaded archives |
| `installed.list` | One line for each package: `name,version,is_dependency` |
| `packages/<name>@<version>/.WIZARD` | Procedure |
| `packages/<name>@<version>/.PACK` | Checksums of the files |
| `packages/<name>@<version>/.INSTALL` | Prefix and answers, `key=value` |
| `packages/<name>@<version>/.INTEGRATION` | Journal, see below |
| `packages/<name>@<version>/.DEPENDS` | Its dependencies, one specifier per line |
| `.lock` | Held by the program that is changing the packages |

The configuration file is described in the
[user guide](../user/configuration.md#the-configuration-file).

### Integration journal

One line for each change, with fields separated by tabs. In a field, `\t`, `\n`, `\r` and `\\`
stand for the special characters.

| First field | Next fields |
|-------------|-------------|
| `env` | name, value |
| `path` | folder |
| `registry` | key, name, type, value |
| `shortcut` | file |
| `service` | name |
| `watch` | folder, command |
| `launcher` | file |

The journal also decides who owns a name: a second package that wants the same variable gets a
warning, and the first one keeps it.

## Other languages

`header_gen` writes the declarations of a C header for another language, from the templates in
`tools/langpacks`. Python is provided:

```bash
python tools/header_to_py.py lib/libwconr/include/libwconr.h python > bindings.py
```

To add a language, copy `tools/langpacks/python` and adapt its templates and `converter.xml`.
