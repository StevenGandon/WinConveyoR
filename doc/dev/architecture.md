# Architecture

- [The parts](#the-parts)
- [An installation, step by step](#an-installation-step-by-step)
- [Rules to keep](#rules-to-keep)

## The parts

```mermaid
flowchart LR
    gui[gui] -->|runs| wcr[wcr]
    wcr --> py[Python wrapper]
    daemon[wcr-daemon] --> py
    py -->|ctypes| lib[libwconr]
    lib -->|HTTP| http[Web server]
    lib -->|WCR, port 1674| mirror[wcrmirror]
    http --- files[(Source files)]
    mirror --- files
    wcrmgr[wcrmgr] -->|WCR| mirror
    packager[wcrpackager] -->|archives| wcrmgr
    gui -->|HTTP| api[Hub API]
    api --- db[(PostgreSQL)]
```

| Part | Responsibility |
|------|----------------|
| `libwconr` | Everything about packages: sources, downloads, checksums, procedures, system integration, list of what is installed |
| Python wrapper | The functions of the library as Python methods, and what they share (`find_package`, `upgrade_package`) |
| `wcr` | Arguments, questions, display, JSON |
| `wcr-daemon` | When to run the jobs |
| `gui` | Screens. It runs `wcr` and reads its JSON, and calls the hub over HTTP. |
| `wcrmirror` | Serves a source over the WCR protocol and changes it for `wcrmgr` |
| `wcrpackager` | Turns files and a `config.yaml` into a package |
| `api` | Accounts and shared packages. Independent of the sources. |

`wcr` contains the compiler of `wcrpackager`, for `--procedure FILE.yaml`
(`cli/src/cli/procedure.py`).

### Display of the command line

`cli/src/graphic` holds what `wcr` shows in a terminal: `terminal.py` (colours, symbols, tables),
`live.py` (the line that moves while the library works, drawn by a thread) and the look of the bar
and of the spinner in `assets/cli/graphic/patterns`. `wcrmgr`, `wcrpackager` and `wcrmirror` have
the same `terminal.py` in `hosting/mirror-server/src/common`: a test checks that the two files are
identical.

When the output is not a terminal, `wcr` prints other, stable lines (`_succeed(plain, text)` in
`cli.py`) or JSON. The graphical interface, the service and the scripts read them: change them with
care.

## An installation, step by step

`wcr install gcc`:

1. `wcr` loads `~/.config/wcr/config` with `load_state`.
2. It asks each source for the description of `gcc` and keeps the most recent version made for
   this system (`pkg_specifier.c`, `pkg_variant.c`).
3. It asks the questions of the package, if it runs in a terminal (`get_package_options`).
4. `install_package_opts` (`install_package.c`) installs the missing dependencies first, marked
   as such.
5. It downloads the archive to the cache and compares its SHA-256 with the description.
6. It extracts the archive in `packages/<name>@<version>`.
7. It opens the `.WIZARD` file, picks the section for this system (`wizard_runner.c`) and runs the
   instructions (`vm*.c`). The `env`, `path_add`, `service`... instructions go through
   `integration.c`, which writes each change in a journal.
8. If a step fails, the changes in the journal are undone.
9. It saves the prefix and the answers in `.INSTALL`, for the uninstallation, and adds the package
   to `installed.list`.

An uninstallation runs the `uninstall` section with the saved values, undoes the journal, then
removes the package from the list.

## Rules to keep

- **Logic about packages goes in the library**, so that the command, the service and other
  programs behave the same.
- **The library never prints and never asks.** It sends [events](libwconr.md#events) and takes
  answers as parameters.
- **The interface never parses text meant for people.** If it needs something, add it to the JSON
  output of `wcr`.
- **Code for one system stays in one file**: `integration_posix.c` and `integration_win.c` share
  the interface `integration_backend.h`; `net_compat.c` and `process.c` hide the other
  differences.
- **`assets/wizard/instructions_v0.xml` is the only definition of the instructions.** The packager
  and the library both read it.
- **What comes from a source is not trusted.** Check sizes, names and paths before use.
