# Package format

- [The archive](#the-archive)
- [The description](#the-description)
- [A source](#a-source)
- [Add an instruction](#add-an-instruction)

To write a package, read [Create a package](../user/create-a-package.md).

## The archive

`wcrpackager` writes `<name>_<architecture>_<system>_<version>.tar.gz`, with dashes instead of
dots in the version. It contains:

| File | Content |
|------|---------|
| `package.tar.gz` | The files of the package |
| `.WIZARD` | The [compiled procedure](../wizard_file_format.md) |
| `.PACK` | Checksums of the files |

The same input always gives the same archive: dates, owners and order are fixed.

`.PACK` starts with `ff 45 87 90`, then the number of files (8 bytes). For each file: length of the
name (8 bytes), name, SHA-256 (32 bytes), MD5 (16 bytes). Integers are big-endian.

## The description

`infos_<name>_<architecture>_<system>_<version>` is a JSON file:

```json
{
    "package": "hello",
    "version": "1.0.0",
    "description": "Prints a greeting",
    "architecture": "any",
    "depends": [],
    "machine": "any"
}
```

The server adds the location of the archive (`address`), its `SHA256`, `MD5sum` and `size`, and
the date (`added_at`).

## A source

A source is a folder of files. Any web server can publish it, and `wcrmirror` serves the same
folder over the [WCR protocol](../protocol_rfc.md).

| File | Content |
|------|---------|
| `pkgs.list` | One line for each package: `name,latest_version,/register/name.list,checksum` |
| `checksum.hsh` | SHA-256 of `pkgs.list` |
| `register/<name>.list` | One block for each build, see below |
| `pkgs/*.json` | Descriptions |
| `pkgs/*.tar.gz` | Archives |
| `backups/` | Previous lists |

```text
Architecture: x64
Version: 1.0.0
Machine: Windows
Location: /pkgs/gcc_x64_windows_1-0-0.json
```

Each file gives the checksum of the next: `checksum.hsh`, then `pkgs.list`, then the `register`
file. The description gives the checksum of the archive. The chain is not signed, so it protects
against damaged files, not against a source that lies.

Change a source with `wcrmgr` or `wcrsource.py`, never by hand.

## Add an instruction

Example: a `touch` instruction that creates an empty file.

1. **Declare it** in `assets/wizard/instructions_v0.xml`, with the next free code. Never change or
   reuse an existing code: published packages contain it.

   ```xml
   <op name="touch" code="20">
       <arg type="str" label="path"></arg>
   </op>
   ```

2. **Accept it in the configuration**, in the `steps` schema of
   `hosting/mirror-server/src/builder/config/reader.py`:

   ```python
   "touch": ConfigSchema({
       "path": ConfigKey(str, required=True)
   }),
   ```

3. **Run it**: write a `vm_handle_touch` function in `lib/libwconr/src/vm_handlers.c`, next to
   `vm_handle_mkdir`, and add it to the table at the end of the file. The variables are already
   replaced in the arguments. Return `0` for a success.
4. **If it changes the system**, go through `integration.c`, so that the change is in the journal
   and can be undone. Do it for both `integration_posix.c` and `integration_win.c`.
5. **Test it** in `tests/units/libwconr/test_wizard.c` and `tests/integration`.
6. **Document it** in [`config.yaml`](../config_documentation.md#steps), in the
   [opcode table](../wizard_file_format.md#instructions) and in
   [Create a package](../user/create-a-package.md).

An older client stops with an error when it meets an instruction that it does not know. Mention
the new instruction in the notes of the release.
