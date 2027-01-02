# `.WIZARD` file format

A `.WIZARD` file is a compiled [procedure](config_documentation.md). The packager writes it
(`hosting/mirror-server/src/wizard`) and `libwconr` runs it (`lib/libwconr/src/pars_wizard.c`,
`vm*.c`, `wizard_*.c`).

```text
file header        27 bytes
section header     16 bytes + 28 bytes for each section
sections           code of each job
string table       every text, stored once
```

Integers are unsigned and big-endian. Before each section and before the string table, the
writer adds `0xCD` bytes up to the alignment given by the flags (8 by default).

## File header

| Field | Bytes | Value |
|-------|-------|-------|
| `magic` | 4 | `42 a4 09 67` |
| `endianness` | 1 | `0` big, `1` little. `libwconr` reads big-endian files only. |
| `version` | 2 | High byte: major. Low byte: minor. Now `0.1`. |
| `flags` | 4 | Bit 0: align on 8 bytes. Bit 1: align on 16 bytes. Never both. |
| `section_header_off` | 8 | Position of the section header in the file |
| `strndx_off` | 8 | Position of the string table in the file |

The version selects the instruction set in `instructions_v0.xml`.

## Section header

| Field | Bytes | Value |
|-------|-------|-------|
| `header_size` | 8 | Size of the section header |
| `section_count` | 8 | Number of sections, at most 1000 |

Then, for each section:

| Field | Bytes | Value |
|-------|-------|-------|
| `name_ref` | 4 | Name, as a position in the string table |
| `type` | 4 | See below |
| `flags` | 4 | See below |
| `size` | 8 | Size of the content |
| `offset` | 8 | Position of the content in the file |

| Type | Section | Content |
|------|---------|---------|
| `0x00` | generic | Not used |
| `0x01` | install | Instructions |
| `0x02` | uninstall | Instructions |
| `0x03` | purge | Instructions |
| `0x04` | build | Instructions, never run |
| `0x05` | metadata | One zero byte. The metadata are in the `infos_...` file. |
| `0x06` | options | `option` instructions |

| Flag | System |
|------|--------|
| `0x00` | Any |
| bit 0 | Windows |
| bit 1 | POSIX |
| bit 2 | Linux |
| bit 3 | macOS |

For a job, the client runs one section only: the first that exists among its own system, POSIX
(Linux and macOS), then any.

## Instructions

Each instruction is an opcode on 2 bytes, followed by its arguments:

| Argument | Bytes | Encoding |
|----------|-------|----------|
| `u8`, `u16`, `u32`, `u64` | 1, 2, 4, 8 | The integer |
| `str` | 4 | Position in the string table |
| `type[]` | 4 + n × size | Number of items, then the items |

| Opcode | Name | Arguments |
|--------|------|-----------|
| 0 | `noop` | |
| 1 | `mkdir` | `path` |
| 2 | `copy` | `from`, `to` |
| 3 | `run` | `tool`, `args` (`str[]`) |
| 4 | `chmod` | `path`, `mode` (`u16`) |
| 5 | `remove` | `path` |
| 6 | `remove_tree` | `path` |
| 7 | `copy_tree` | `from`, `to` |
| 8 | `rmdir` | `path` |
| 9 | `move` | `from`, `to` |
| 10 | `move_tree` | `from`, `to` |
| 11 | `chown` | `path`, `user` |
| 12 | `chmod_str` | `path`, `mode` |
| 13 | `option` | `name`, `type`, `prompt`, `default` |
| 14 | `env` | `name`, `value` |
| 15 | `path_add` | `path` |
| 16 | `registry` | `key`, `name`, `type`, `value` |
| 17 | `shortcut` | `name`, `target`, `args`, `icon`, `location` |
| 18 | `service` | `name`, `command`, `description` |
| 19 | `watch` | `path`, `command` |

Arguments are `str` unless noted. This table comes from `assets/wizard/instructions_v0.xml`, which
both the packager and the library read. To add an instruction, see
[Package format](dev/package-format.md#add-an-instruction).

## String table

For each text: its length on 4 bytes, then its UTF-8 bytes, without a final zero. A reference is
the position of the length, counted from the start of the table.
