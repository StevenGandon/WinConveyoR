# Package configuration: `config.yaml`

A `config.yaml` file describes a package and what to do when it is installed, uninstalled or
purged. `YAMLConfigReader` (`hosting/mirror-server/src/builder/config`) checks it, then compiles
it into a [`.WIZARD`](wizard_file_format.md) file.

This page is the reference. To learn by example, read
[Create a package](user/create-a-package.md).

- [Structure](#structure)
- [`metadata`](#metadata)
- [`options`](#options)
- [Jobs](#jobs)
- [`when`: one step for one system](#when-one-step-for-one-system)
- [Steps](#steps)
- [Variables](#variables)
- [Errors](#errors)

## Structure

```yaml
wizard:
  version: 1
  metadata: { name: hello, version: "1.0.0" }
  options: []
  install:
    steps: []
  uninstall:
    steps: []
  purge:
    steps: []
```

Every key goes under `wizard`, and all of them are optional.

| Key | Meaning |
|-----|---------|
| `version` | Version of this format, an integer. Only `1` exists. Without it, the compiler warns and uses the latest. |
| `metadata` | Identity of the package |
| `options` | Questions asked before the installation |
| `install` | Steps of `wcr install` and `wcr upgrade` |
| `uninstall` | Steps of `wcr uninstall`, `wcr purge` and `wcr upgrade` |
| `purge` | Steps of `wcr purge`, after those of `uninstall` |
| `build` | Compiled into the file, but no program runs it |

## `metadata`

| Field | Type | Default | Meaning |
|-------|------|---------|---------|
| `name` | string | `new_package` | Name of the package |
| `description` | string | `new package.` | One sentence |
| `version` | string | `1.0.0` | Version. Put it in quotes, or YAML reads `1.0` as a number. |
| `deps` | list | `[]` | Names of the packages needed |
| `machine` | string | `any` | `any`, `windows`, `linux`, `macos` or `posix` |
| `architecture` | string | `any` | `any`, `x64`, `arm64`... |

The packager writes these fields in the `infos_...` file, not in the `.WIZARD` file.

## `options`

A list of questions. The answers become [variables](#variables).

| Field | Default | Meaning |
|-------|---------|---------|
| `name` | Required | Letters, digits and `_`, not starting with a digit. Unique. |
| `type` | `string` | `string`, `path`, `user` (must exist on the computer) or `mode` (octal permissions) |
| `prompt` | The name | Question shown to the user |
| `default` | Empty | Answer used with `--yes`. It can contain variables. |

## Jobs

`install`, `uninstall`, `purge` and `build` have the same fields:

| Field | Meaning |
|-------|---------|
| `steps` | List of [steps](#steps), run in order. The first failure stops the job. |
| `requires.tools` | List of the tools needed. For information only: nothing checks it. |

## `when`: one step for one system

```yaml
- copy:
    when:
      os: windows
    from: hello.exe
    to: ${MACHINE_BIN}/hello.exe
```

| `when.os` | The step runs on |
|-----------|------------------|
| `any` (default) | Every system |
| `windows` | Windows |
| `linux` | Linux |
| `macos` | macOS |
| `posix` | Linux and macOS |

The compiler writes one complete section for each system named in the job. The client runs only
the most precise section for its system. You do not have to think about it: the steps that apply
to several systems are copied in each section, in the same order.

## Steps

A step is a dictionary with exactly one key, the instruction. All the fields are strings, except
where noted.

### Files

| Step | Fields | Effect |
|------|--------|--------|
| `mkdir` | `path` | Create a folder and its parents. No error if it exists. |
| `rmdir` | `path` | Delete an empty folder |
| `copy` | `from`, `to` | Copy a file. The destination folder must exist. |
| `copy_tree` | `from`, `to` | Copy a folder and its content |
| `move` | `from`, `to` | Move a file, on the same disk |
| `move_tree` | `from`, `to` | Move a folder, on the same disk |
| `remove` | `path` | Delete a file |
| `remove_tree` | `path` | Delete a folder and its content |
| `chmod` | `path`, `mode` (integer) | Set the permissions, for example `0755`. No quotes. |
| `chmod_str` | `path`, `mode` | The same with a text, so `mode` can be a variable |
| `chown` | `path`, `user` | Change the owner |

### Programs

| Step | Fields | Effect |
|------|--------|--------|
| `run` | `tool`, `args` (list, optional) | Run a program found in the `PATH`, without a shell |

### System integration

These steps belong in `install`. The library records what they did in a
[journal](dev/libwconr.md#integration-journal) and undoes it at the uninstallation.

| Step | Fields | Effect |
|------|--------|--------|
| `env` | `name`, `value` | Environment variable of the user |
| `path_add` | `path` | Folder added to the `PATH` |
| `registry` | `key`, `value`, `name` (default: empty), `type` (`string`, `expand` or `dword`) | Value in the Windows registry |
| `shortcut` | `name`, `target`, `args`, `icon`, `location` (`start_menu` or `desktop`) | Shortcut. Only `name` and `target` are required. |
| `service` | `name`, `command`, `description` (optional) | Service, started at once |
| `watch` | `path`, `command` | Command run by `wcr-daemon` when the folder changes |

## Variables

`${NAME}` is replaced when the step runs, in every string field.

| Variable | Meaning |
|----------|---------|
| `${PREFIX}` | Installation folder |
| `${MACHINE_BIN}`, `${MACHINE_LIB}`, `${MACHINE_INCLUDE}`, `${MACHINE_MAN}` | `bin`, `lib`, `include` and manual folders of the prefix |
| `${PKG_NAME}`, `${PKG_VERSION}` | Identity of the package |
| `${PKG_DIR}` | Folder where the files of the package are extracted |
| `${USER}` | Current user |
| `${<option>}` | Answer to an [option](#options) |

A relative path starts in `${PKG_DIR}`.

## Errors

The compiler reports all the problems, then stops. The most frequent:

| Message | Cause |
|---------|-------|
| `Missing configuration root 'wizard'` | The first key is not `wizard` |
| `Invalid step ...` | Unknown instruction |
| `Wrongly indented step` | Two instructions in the same list item |
| `... is required` | A field is missing |
| `when.os '...' should be one of ...` | Unknown system |
