# Command reference

```text
wcr <command> [arguments] [options]
```

## Commands

| Command | Other names | Effect |
|---------|-------------|--------|
| `update [package]` | `-u`, `--update` | Refresh the package lists. With a package, then show its versions. |
| `search [text]` | | List the available packages, or those whose name contains the text |
| `info <package>` | | Show the versions of a package |
| `info <package>:<version>` | | Show one version in detail |
| `options <package>` | | Show the install options of a package |
| `install <package>...` | `-i`, `--install` | Install packages and their dependencies |
| `upgrade [package]...` | | Replace all the packages, or some, with the most recent version |
| `outdated` | | List the installed packages that have a newer version |
| `list` | `--list` | Show the installed packages |
| `uninstall <package>[:version]...` | `--uninstall`, `remove` | Remove packages |
| `purge <package>[:version]...` | | Remove packages and their data |
| `autoremove` | | Remove the dependencies that no package needs any more |
| `clean` | | Delete the downloaded archives |
| `check` | | Compare your copy of the lists with the sources |
| `check <package>[:version]` | | Compare a downloaded archive with the checksum of the source |
| `integrations [package]` | | Show what packages registered in the system |
| `source` | `sources` | Show the sources |
| `source add [http\|wcr] <address>` | | Add a source |
| `source set <address>` | | Change the key or the certificates of a source |
| `source remove <address>` | | Remove a source |
| `download <url> [folder]` | `-d`, `--download` | Download a file, in the current folder by default |
| `register` | | Create an account on the community hub |
| `login` | | Sign in to the community hub |
| `help` | `-h`, `--help`, `-?`, `/?`, `/h` | Show the help |

`source add` guesses the protocol: `http` if the address starts with `http://` or `https://`,
`wcr` otherwise.

## Names of packages

```text
name[:version][@architecture][#system]
```

Examples: `gcc`, `gcc:1.0.0`, `gcc@x64`, `"gcc:1.0.0@x64#windows"`.

## Options

| Option | Effect |
|--------|--------|
| `-y`, `--yes` | Use the default values and ask nothing |
| `--json` | Print the result as JSON |
| `--verbose` | Show every step |
| `-v`, `--version` | Show the version of `wcr` |
| `--no-color`, `-ncolor` | No colours |
| `--no-ansi`, `-nansi` | No colours and no cursor movement |
| `--ascii`, `-ascii` | Only ASCII characters |

## Options with a value

Write `--name=value` or `--name value`.

| Option | For | Effect |
|--------|-----|--------|
| `-p`, `--prefix DIR` | `install`, `options` | Install in this folder |
| `-s`, `--set NAME=value,...` | `install` | Answer the options of the package |
| `-P`, `--procedure FILE` | `install`, `options` | Use this procedure (`.yaml` or `.WIZARD`) |
| `--source ADDRESS` | `install`, `options` | Use only this source, without saving it |
| `--key KEY` | `source add`, `source set` | Access key of a protected source. `--key=-` asks for it. |
| `--user NAME` | `source add`, `source set` | User name sent with the access key, `wcr` by default (HTTP sources) |
| `--ca FILE` | `source add`, `source set` | Certificate to trust for this source (HTTPS sources) |
| `--cert FILE`, `--cert-key FILE` | `source add`, `source set` | Certificate that identifies you, and its private key (HTTPS sources) |
| `--pubkey FILE` | `source add`, `source set` | Public key of the server (`wcr` sources) |
| `-ts`, `--terminal-support VALUE` | all | `allansi`, `256color`, `88color`, `16color`, `colorless` or `noansi` |
| `-chst`, `--charset VALUE` | all | `utf8` or `ascii` |

`wcr` detects your terminal by itself. Use the last two only if the display is wrong. For the
first three, see [Install options and procedures](install-options.md).

## Display

In a terminal, `wcr` shows colours, tables and the progress of the downloads. `✓` is a success,
`!` a warning and `✗` a failure, with its reason below. When the output goes to a file or to
another program, it is plain text or [JSON](#json-output), without colours or progress.

**Ctrl+C** stops at once. What was begun is undone: a package is never half installed, and an
interrupted upgrade puts the previous version back.

Several `wcr` commands, the graphical interface and the background service can run at the same
time: they take turns.

## Exit codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Failure |
| `130` | Stopped with Ctrl+C |

- `update` succeeds if at least one source answers.
- `install`, `uninstall`, `purge` and `upgrade` go on with the next packages when one fails, and
  fail at the end.
- `upgrade` skips the packages that no source offers, for instance those of the
  [hub](community-hub.md), unless you name them.
- `check` fails if a list is out of date, if a source does not answer, or if an archive is
  different or missing. You can use it in a script.

## JSON output

`search`, `list`, `info`, `options`, `outdated`, `integrations`, `source` and
`check <package>` accept `--json`. All of them except `check` also print JSON when the output
goes to a file or to another program. Messages go to the error output.

| Command | Result |
|---------|--------|
| `search` | `[{"name": "wizard_demo", "version": "1.0.0"}]` |
| `list` | `[{"name": "wizard_demo", "version": "1.0.0", "is_dependency": false}]` |
| `outdated` | The same as `list`, with `"available": "2.0.0"` |
| `info wizard_demo` | `[{"version": "1.0.0", "arch": "any", "machine": "any"}]` |
| `info wizard_demo:1.0.0` | An object with `name`, `version`, `arch`, `machine`, `description`, `address`, `SHA256`, `MD5sum`, `depends`, `size` and `added_at` |
| `options wizard_demo` | `[{"name": "BIN_MODE", "type": "mode", "prompt": "Binary permissions", "default": "0755"}]` |
| `source` | `[{"url": "https://packages.example.org", "proto": "http", "protected": true, "encrypted": false, "user": null, "pubkey": null, "ca": "/home/ann/keys/ca.pem", "cert": null, "cert_key": null}]` |
| `integrations` | A list of objects with `package`, `version`, `kind` and the details of each kind |
| `check wizard_demo` | An object with `package`, `expected`, `actual` and `match`: `1` same, `0` different, `-1` not in the cache |

## Other programs

| Program | Role | Page |
|---------|------|------|
| `wcr-daemon` | Background service | [Background service](background-service.md) |
| `wcrmirror` | Package server | [Host a mirror](host-a-mirror.md) |
| `wcrmgr` | Manage the packages of a server | [Host a mirror](host-a-mirror.md#manage-the-packages) |
| `wcrpackager` | Build a package | [Create a package](create-a-package.md) |
| `wcrgenkey` | Create the keys of a server | [Host a mirror](host-a-mirror.md#protect-the-server) |
| `wcrgencert` | Create the HTTPS certificates of a server and of its users | [Host a mirror](host-a-mirror.md#with-a-web-server-1) |
| `header_gen` | Write bindings of `libwconr` for another language | Below |

`header_gen` reads a C header and prints the matching declarations. Python is the language
provided:

```bash
header_gen libwconr.h python > libwconr.py
```
