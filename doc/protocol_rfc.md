# WCR protocol

The WCR protocol carries the packages between `wcr` and a `wcrmirror` server, and lets `wcrmgr`
administer this server. The server is in `hosting/mirror-server`, the client in
`lib/libwconr/src/wcr_client.c`.

- [Messages](#messages)
- [Connection](#connection)
- [Actions](#actions)
- [Errors](#errors)
- [Encryption](#encryption)
- [Security notes](#security-notes)

## Messages

TCP, port 1674 by default. Each message has a header of 14 bytes, in big-endian order:

| Field | Bytes | Value |
|-------|-------|-------|
| `magic` | 4 | `0xffc407ec` |
| `flags` | 2 | `0`, reserved |
| `size` | 8 | Size of the payload |
| `payload` | `size` | JSON object, or raw content |

Limits of the server: 2 GiB for a payload, 1 MiB before the client has a session, and 60 seconds
between two pieces of the same message. A message with another magic or a larger size is refused.

A request is always a JSON object:

```json
{"action": "user", "data": {"password": "my-access-key"}}
```

So is a normal answer. `code` is `0` for a success and `1` for an error:

```json
{"action": "user", "data": {"msg": "ok", "session_id": 123456789}, "code": 0}
```

Five actions answer with **raw content** instead, marked in the tables below. On error, they
answer with the JSON object, so check whether the payload is an error object first.

## Connection

1. If the server uses encryption, send `init_rsa`. See [Encryption](#encryption).
2. Open a session: `user` to read packages, `connect` to administer.
3. Send the `session_id` in the `data` of every next request.
4. Finish with `goodbye`.

A session belongs to the connection that opened it. It cannot be used from another one.

## Actions

### Without a session

| Action | Data | Answer |
|--------|------|--------|
| `hello` | | `msg`: a welcome text |
| `init_rsa` | `key`: public key of the client, PEM | `msg`: `ok` |
| `user` | `password`: access key (`WCR_ACCESS`) | `session_id`, with the right to read |
| `connect` | `password`: administrator password (`WCR_PASSWORD`) | `session_id`, with all rights |
| `goodbye` | | `msg`: `goodbye`, then the server closes the connection |

### Read (session of `user` or `connect`)

| Action | Data | Raw answer |
|--------|------|------------|
| `get_hash` | | Checksum of the list of packages |
| `get_listing` | | One line for each package: `name latest_version checksum` |
| `get_package_listing` | `package_name` | One line for each build: `version architecture machine location_hash` |
| `get_package_metadata` | `package_name`, `location_hash` | JSON description of the build |
| `get_file` | `package_name`, `location_hash` | The archive |

`location_hash` is the SHA-256, in hexadecimal, of the location of the build on the server. Take
it from `get_package_listing`. Lines end with `\r\n`.

### Administer (session of `connect`)

| Action | Data | Effect |
|--------|------|--------|
| `list_packages` | | `packages`: the names |
| `new_package` | `package_name` | Create an empty package |
| `add_package_binary` | `package_data`, `archive_size` | Add a build, see below |
| `add_package` | `package_data`, `package_archive` (base64) | The same in one message |
| `remove_package` | `package_name`, `package_hash` (a `location_hash`) | Remove a build |
| `purge_package` | `package_name` | Remove a package and its builds |
| `undo`, `redo` | | Undo or redo the last change of this session |
| `write` | | Save the changes on the disk. Without it they are lost. |
| `list_backups` | | `msg`: list of the backups |
| `restore_backup` | `backup_name` | Go back to a backup |
| `disconnect` | | Close the session, not the connection |

`package_data` is the content of the `infos_...` file made by `wcrpackager`.

To send an archive with `add_package_binary`: send the request, wait for the answer `ready`, send
exactly `archive_size` raw bytes **without any header**, then wait for the answer `ok`.

## Errors

The text is in `data.msg`.

| `msg` | Meaning |
|-------|---------|
| `ko` | A field is missing in `data` |
| `invalid_password` | Wrong password or access key |
| `invalid_session_id` | Unknown session |
| `unauthorized_session` | The session belongs to another connection |
| `permission_not_match` | The action needs `connect`, not `user` |
| `not_found`, `package_not_found`, `package_listing_not_found` | Nothing with this name or hash |
| `action not found: '...'.` | Unknown action. The `action` of the answer is `unknown`. |
| `failed to parse json message.`, `missing fields in json.` | Malformed request |
| `server error: ...` | Unexpected failure of the server |

## Encryption

Encryption is optional and applies to the payloads. The server has an RSA key, and gives its
public half to the users. The client creates its own key of 2048 bits for each connection and
sends the public half in `init_rsa`. From then on, each side encrypts with the key of the other.

An encrypted payload is made of:

| Part | Bytes | Content |
|------|-------|---------|
| Key | 256 with a key of 2048 bits | AES-256 key of this message, encrypted with RSA-OAEP (SHA-256) |
| IV | 16 | Random |
| Text | Variable | The payload, encrypted with AES-256-CBC and PKCS#7 padding |

`init_rsa` itself is encrypted with the key of the server. A server with a key refuses the
messages that are not encrypted. The [cryptography notes](cryptographic_documentation.md)
(French) explain these choices.

## Security notes

- Without encryption, the passwords travel in clear text. Use encryption, or HTTPS, on any
  network that you do not control.
- Encryption hides the messages but does not sign them. The raw bytes of `add_package_binary` are
  not encrypted. The client checks each downloaded archive against its SHA-256.
- The client must get the public key of the server from a trusted place, not from the connection.
