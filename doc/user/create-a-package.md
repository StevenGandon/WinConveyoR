# Create a package

A package is a folder of files plus a YAML file that says how to install and remove them. The
tool `wcrpackager` turns them into an archive. It comes with the **server** component
([Installation](installation.md#before-you-start)).

- [Your first package](#your-first-package)
- [Description](#description)
- [Options](#options)
- [Steps](#steps)
- [Variables](#variables)
- [System integration](#system-integration)
- [One procedure for each system](#one-procedure-for-each-system)
- [Good habits](#good-habits)

## Your first package

### 1. Prepare the files

```bash
mkdir -p greet/data
printf '#!/bin/sh\necho "Hello from greet."\n' > greet/greet
echo "language=en" > greet/data/greet.conf
```

### 2. Write `greet.yaml`

Put it next to the `greet` folder, not inside.

```yaml
wizard:
  version: 1

  metadata:
    name: greet
    description: "Says hello"
    version: "1.0.0"
    deps: []
    machine: posix
    architecture: any

  options:
    - name: BIN_DIR
      prompt: "Folder for the program"
      type: path
      default: "${MACHINE_BIN}"

  install:
    steps:
      - mkdir:
          path: ${BIN_DIR}
      - copy:
          from: greet
          to: ${BIN_DIR}/greet
      - chmod_str:
          path: ${BIN_DIR}/greet
          mode: 0755
      - mkdir:
          path: ${PREFIX}/share/greet
      - copy:
          from: data/greet.conf
          to: ${PREFIX}/share/greet/greet.conf

  uninstall:
    steps:
      - remove:
          path: ${BIN_DIR}/greet
      - remove_tree:
          path: ${PREFIX}/share/greet
```

In `from`, write the paths relative to your folder of files.

### 3. Build

```bash
wcrpackager greet greet.yaml
```

Two files appear in the `temp` folder of the current directory:

| File | Content |
|------|---------|
| `greet_any_posix_1-0-0.tar.gz` | The package |
| `infos_greet_any_posix_1-0-0` | Its description, in JSON |

### 4. Publish and test

[Publish the two files on a mirror](host-a-mirror.md#add-a-package), then:

```console
$ wcr update
$ wcr install -y greet
$ greet
Hello from greet.
$ wcr uninstall greet
```

Always test the removal too, and check that no file is left.

## Description

| Field of `metadata` | Meaning | Example |
|---------------------|---------|---------|
| `name` | Name of the package. Use letters, digits, `-` and `_`. | `greet` |
| `description` | One short sentence | `"Says hello"` |
| `version` | Version, between quotes | `"1.0.0"` |
| `deps` | Names of the packages to install before this one | `[wizard_demo]` |
| `machine` | `any`, `posix`, `linux`, `windows` or `macos` | `posix` |
| `architecture` | `any`, `x64`, `arm64`... | `any` |

## Options

An option is a question to the person who installs the package. Its answer becomes a variable
that you can use in the steps.

| Field | Meaning |
|-------|---------|
| `name` | Name of the variable, without `${}` |
| `prompt` | The question |
| `type` | `path`, `user`, `mode` (octal permissions) or `string` |
| `default` | Proposed value. It can contain variables. |

`wcr` checks that a user exists and that a mode is valid before it starts. The answers are
saved, so that the `uninstall` steps receive the same values.

## Steps

| Step | Fields | Effect |
|------|--------|--------|
| `mkdir` | `path` | Create a folder, and its parents if needed |
| `copy` | `from`, `to` | Copy a file. Create the folder first with `mkdir`. |
| `copy_tree` | `from`, `to` | Copy a folder and its content |
| `move` | `from`, `to` | Move a file |
| `move_tree` | `from`, `to` | Move a folder and its content |
| `remove` | `path` | Delete a file |
| `rmdir` | `path` | Delete an empty folder |
| `remove_tree` | `path` | Delete a folder and its content |
| `chmod` | `path`, `mode` | Set the permissions. `mode` is a fixed number, such as `0755`. |
| `chmod_str` | `path`, `mode` | The same, but `mode` can be a variable, such as `${BIN_MODE}` |
| `chown` | `path`, `user` | Set the owner |
| `run` | `tool`, `args` | Run a program |

```yaml
- run:
    tool: python3
    args:
      - setup.py
      - --quiet
```

The program is searched in the `PATH`. To run a file of the package, start its name with `./`, or with
`.\` on Windows: some computers never look in the current folder.

If a step fails, the installation stops and `wcr` reports a failure.

If a step fails, `wcr` undoes the [system integration](#system-integration) already done.

The steps go in these sections:

| Section | When `wcr` runs it |
|---------|--------------------|
| `install` | `wcr install` and `wcr upgrade` |
| `uninstall` | `wcr uninstall`, `wcr purge` and `wcr upgrade` |
| `purge` | `wcr purge`, after `uninstall`. Delete the data of the user here. |
| `build` | Never. Give files that are already compiled. |

## Variables

| Variable | Default value on Linux and macOS |
|----------|----------------------------------|
| `${PREFIX}` | `~/.local`, or the folder given with `--prefix` |
| `${MACHINE_BIN}` | `${PREFIX}/bin` |
| `${MACHINE_LIB}` | `${PREFIX}/lib` |
| `${MACHINE_INCLUDE}` | `${PREFIX}/include` |
| `${MACHINE_MAN}` | `${PREFIX}/share/man` |
| `${USER}` | The person who installs |
| `${PKG_NAME}` | Name of the package |
| `${PKG_VERSION}` | Version of the package |
| `${PKG_DIR}` | Folder that contains the extracted files |

The options of the package and the environment variables also work.

## System integration

These steps go in `install`. Write **nothing** in `uninstall` for them: `wcr` remembers what it
did and undoes it.

| Step | Fields | Effect |
|------|--------|--------|
| `env` | `name`, `value` | Set an environment variable for the user |
| `path_add` | `path` | Add a folder to the `PATH` |
| `shortcut` | `name`, `target`, and optionally `args`, `icon`, `location` | Create a shortcut. `location` is `start_menu` (default) or `desktop`. |
| `service` | `name`, `command`, and optionally `description` | Install and start a service. Administrator terminal needed on Windows. Skipped on macOS. |
| `registry` | `key`, `value`, and optionally `name`, `type` | Write a value in the Windows registry. `type` is `string` (default), `expand` or `dword`. |
| `watch` | `path`, `command` | Run a command when the content of a folder changes. Needs [`wcr-daemon`](background-service.md#watched-folders). |

```yaml
- env:
    name: GREET_HOME
    value: ${PREFIX}/share/greet
- path_add:
    path: ${MACHINE_BIN}
- shortcut:
    name: Greet
    target: ${MACHINE_BIN}/greet
- registry:
    when:
      os: windows
    key: HKCU\Software\Greet
    name: Version
    value: "${PKG_VERSION}"
```

The command of `watch` receives the folder in the `WCR_WATCH_PATH` variable, and the list of
changes in `WCR_WATCH_CHANGES`, one per line. It runs without a shell.

If another package already owns the variable, the service or the registry value, the step is
skipped with a warning.

## One procedure for each system

Add `when` to a step to keep it for one system:

```yaml
- copy:
    when:
      os: windows
    from: greet.exe
    to: ${MACHINE_BIN}/greet.exe
- copy:
    when:
      os: linux
    from: greet
    to: ${MACHINE_BIN}/greet
```

The values are `any` (default), `windows`, `linux`, `macos`, and `posix` for both Linux and macOS.
Steps without `when` run everywhere.

## Good habits

- Install only under `${PREFIX}`, or in a folder chosen through an option.
- Write one removal step for each file you install. Do not use `remove_tree` on a shared
  folder such as `${MACHINE_BIN}`: it would delete the files of other packages.
- Give a new `version` to each change. Do not replace a published version.
- Do not write absolute paths: several versions of your package can be installed, each in its own
  `${PREFIX}`.
- Test with `--prefix="$HOME/test"`: everything must land in this folder.

Three complete examples are in `hosting/mirror-server/examples`: `wizard_demo` (options, header,
manual page), `integration_demo` (variables, shortcuts, two versions) and `service_demo`. The complete format is described in
[config_documentation.md](../config_documentation.md) (French).

To compile a procedure alone, for `wcr install --procedure`:

```bash
wcrpackager --wizard my_procedure.yaml my_procedure.WIZARD
```
