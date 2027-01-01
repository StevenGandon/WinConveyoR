# WinConveyoR developer guide

This guide is for people who change WinConveyoR, or who use its library or its services in their
own program. To use WinConveyoR, read the [user guide](../user/README.md).

## Start here

| Page | What you learn |
|------|----------------|
| [Architecture](architecture.md) | The parts of the project, and what happens during an installation |
| [Build](build.md) | Build and run each part from the source |
| [Tests](testing.md) | Run the tests and add one |
| [Contributing](../../CONTRIBUTING.md) | Issues, branches, commits and pull requests |

## Reference

| Page | Subject |
|------|---------|
| [Library](libwconr.md) | `libwconr` from C and Python, configuration and cache files |
| [Package format](package-format.md) | Archives, sources, how to add an instruction |
| [`config.yaml`](../config_documentation.md) | Every key of a package configuration |
| [`.WIZARD`](../wizard_file_format.md) | The compiled procedure, byte by byte |
| [WCR protocol](../protocol_rfc.md) | Messages between a client and `wcrmirror` |
| [Hub API](hub-api.md) | Accounts and shared packages |
| [Graphical interface](gui.md) | Electron and React application |
| [Releases and deployment](release.md) | Workflows, versions, secrets |

The comments of the C code also produce reference pages: run `doxygen doc/doxygen/doxydoc` from
the root of the repository, then open `doc/doxygen/html/index.html`.

## Where things are

| Folder | Content | Language |
|--------|---------|----------|
| `lib/libwconr` | The library that does the work | C |
| `lib/wrappers/python` | Python module `libwconr` | Python |
| `cli` | The `wcr` command | Python |
| `daemon` | `wcr-daemon` | Python |
| `gui` | Graphical interface | TypeScript, Electron |
| `api` | Community hub | Python, FastAPI |
| `hosting/mirror-server` | `wcrmirror`, `wcrmgr`, `wcrpackager`, `wcrgenkey`, `wcrgencert` | Python |
| `hosting/source` | Recipes of the official packages, `wcrsource.py` | YAML, Python |
| `hosting/http`, `hosting/docker*` | Containers of the servers | Docker |
| `ansible` | Deployment of the servers | Ansible |
| `assets` | Icons, version, instruction set of the procedures | |
| `scripts` | Build scripts | Bash, Batch, Python |
| `tools` | `header_gen` and its languages | Python |
| `tests` | Unit tests in C, integration tests | C, Python |
| `doc` | This documentation | |
