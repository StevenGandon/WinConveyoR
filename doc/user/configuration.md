# Configuration

## Manage the sources

```bash
wcr source                                        # show them
wcr source add https://packages.example.org       # add a web source
wcr source add mirror.example.org:1674            # add a WCR server
wcr source remove https://packages.example.org    # remove one
wcr update                                        # then refresh the lists
```

These commands write the configuration file for you. The rest of this page explains it.

## The configuration file

| System | File |
|--------|------|
| Linux, macOS | `~/.config/wcr/config` |
| Windows | `%USERPROFILE%\.config\wcr\config` |

The file is optional. Without it, `wcr` uses the public source `https://91.134.65.7`,
then writes the file after the first successful `wcr update`.

It is a text file with one `key=value` per line:

```ini
cache_path=/home/ann/.cache/wcr
source=http https://packages.example.org
source=wcr mirror.example.org:1674
access_key=my-access-key
server_pubkey=/home/ann/keys/mirror.pem
```

| Key | Meaning |
|-----|---------|
| `source=<protocol> <address>` | A source. Repeat the line for each source. |
| `access_key=<key>` | Access key of the source **above** |
| `access_user=<name>` | User name sent with the access key to the source **above** |
| `ca_file=<file>` | Certificate to trust for the source **above** |
| `client_cert=<file>`, `client_key=<file>` | Certificate that identifies you to the source **above**, and its key |
| `server_pubkey=<file>` | Public key of the source **above** |
| `cache_path=<folder>` | Where `wcr` keeps the lists and the packages |
| `assets_path=<folder>` | Internal files of `wcr`. Leave it as it is. |

`wcr update` writes the file again. Comments that start with `#` are accepted but they are
lost at that moment, so keep a copy if they matter to you.

## Sources

There are two protocols:

| Protocol | Address | When to use it |
|----------|---------|----------------|
| `http` | `http://host[:port]` or `https://host[:port]` | The packages are on an ordinary web server |
| `wcr` | `host:port`, usually port 1674 | The server runs `wcrmirror`, with or without protection |

- `wcr install` takes the most recent version of all your sources. If it cannot be installed
  from one source, it tries the next.
- `wcr update` contacts all of them. It succeeds as soon as one of them answers.
- After you change the sources, run `wcr update`.

### Use only one source

As soon as the file contains one `source` line, the public source is no longer used, unless
the file lists it. The shortest useful file is a single line:

```ini
source=http https://packages.example.org
```

## Protected sources

The administrator of a protected source tells you what it asks for.

| You receive | Option | Sources |
|-------------|--------|---------|
| An access key (password) | `--key KEY` | All |
| A user name | `--user NAME`, `wcr` if you have none | `http://`, `https://` |
| The certificate of the server, or of its authority | `--ca FILE` | `https://` |
| A certificate that identifies you, and its private key | `--cert FILE --cert-key FILE` | `https://` |
| The public key of the server | `--pubkey FILE` | `wcr` |

```bash
# a web source, with a password
wcr source add https://packages.example.org --key=-

# the same with a certificate that your system does not know, and one that identifies you
wcr source add https://packages.example.org --key=- --ca=~/keys/ca.pem \
    --cert=~/keys/ann.pem --cert-key=~/keys/ann.key

# a WCR server
wcr source add mirror.example.org:1674 --key=- --pubkey=~/keys/mirror.pem
```

With `--key=-`, `wcr` asks for the key. You can also write `--key=my-access-key`, but the key
then stays in the history of your terminal.

To change a source, give only what changes. An empty value removes a setting:

```bash
wcr source set https://packages.example.org --key=-      # new access key
wcr source set https://packages.example.org --ca=        # trust the system again
```

The [graphical interface](graphical-interface.md#settings) offers the same settings. The
background service uses the sources of this file, with their protection.

Good to know:

- The files are in the PEM format. The private key must not have a password.
- With `--ca`, only this certificate is trusted for this source. There is no option to skip the
  verification.
- The access key is sent to this source only, never to another address.
- An `http://` address does not hide the access key from the network. Prefer `https://`, or a
  `wcr` source with `--pubkey`.
- The access key is stored as plain text, in a file that only you can read on Linux and macOS.
  On Windows, your user folder protects it.

In the file, the settings follow the line of their source:

```ini
source=http https://packages.example.org
access_key=my-access-key
ca_file=/home/ann/keys/ca.pem
client_cert=/home/ann/keys/ann.pem
client_key=/home/ann/keys/ann.key
```

If `wcr update` fails:

| Message | What to check |
|---------|---------------|
| `access refused (HTTP status 401)` | The access key and the user name |
| `access refused (HTTP status 403)` | Your certificate |
| `this server is not trusted` | The file given with `--ca`, and the address: it must be the one written in the certificate |
| `access refused`, for a `wcr` source | The access key, and the file given with `--pubkey` |

## Files used by `wcr`

| Content | Linux and macOS | Windows |
|---------|-----------------|---------|
| Configuration | `~/.config/wcr/config` | `%USERPROFILE%\.config\wcr\config` |
| Account session | `~/.config/wcr/token` | `%USERPROFILE%\.config\wcr\token` |
| Cache | `~/.cache/wcr` | `%LOCALAPPDATA%\cache\wcr` |
| Installed packages | `~/.local` | `%LOCALAPPDATA%\Programs` |
| Variables of the packages | `~/.config/wcr/env.d` | Environment variables of your account |
| Background service | `/etc/wcr.d/daemon.conf` | `%APPDATA%\wcr\daemon.conf` |

The cache contains more than temporary files:

| In the cache | Can I delete it? |
|--------------|------------------|
| Package archives (`.gz`, `.tar.gz`) | Yes, `wcr clean` does it. `wcr` downloads them again. |
| `lists/` | Yes. Run `wcr update` afterwards. |
| `daemon.log`, `daemon.cache` | Yes, while `wcr-daemon` is stopped |
| `installed.list` | **No.** It is the list of your installed packages. |
| `packages/` | **No.** `wcr uninstall` needs it. |

## Environment variables

| Variable | Meaning | Default |
|----------|---------|---------|
| `WCR_API_URL` | Address of the account and community hub service | `https://91.134.65.7/api/v1` |
| `WCR_ACCESS` | Access key for a `wcr` source that has none in the file | none |
| `WCR_PUBKEY` | Public key file for a `wcr` source that has none in the file | none |
| `SSL_CERT_FILE` | Certificates to trust instead of those of the system (Linux, macOS) | none |
| `NO_COLOR` | If it exists, `wcr` does not use colours | none |
| `WCR_CLI` | Program that the graphical interface uses instead of its own `wcr` | none |

```bash
WCR_ACCESS=my-access-key WCR_PUBKEY=~/keys/mirror.pem wcr update
```
