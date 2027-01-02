# Host a mirror

A mirror is a folder of packages served over the network. You need the **server** component
([Installation](installation.md#before-you-start)). Without it, use the Python files in
`hosting/mirror-server`: `python3 wcrmirror.py` instead of `wcrmirror`, and so on, after
`pip install -r requirements.txt`.

## Choose a protocol

| | HTTP | WCR |
|---|------|-----|
| Server | Any web server | `wcrmirror` |
| Default port | 80 or 8080 | 1674 |
| Encryption | With HTTPS | With an RSA key |
| Access key | With the password of the web server | Yes |
| Certificate of each user | With HTTPS | No |
| Remote management with `wcrmgr` | No | Yes |

Both can serve the same folder at the same time. A common choice is a private `wcrmirror` to
manage the packages, and a web server to distribute them.

## Start a server

Use a **copy** of the example mirror, or an empty folder, as the base:

```bash
cp -r hosting/mirror-example ~/my-mirror
WCR_DIR=~/my-mirror WCR_PASSWORD='choose-a-password' wcrmirror
```

| Option | Meaning | Default |
|--------|---------|---------|
| `--port=N` | Port | `1674` |
| `--host=ADDRESS` | Address to listen on | all |

| Variable | Meaning |
|----------|---------|
| `WCR_DIR` | Folder of the mirror. Default: the current folder. |
| `WCR_PASSWORD` | Password of the administrator. **Without it, anybody can change the packages.** |
| `WCR_ACCESS` | Access key asked of the clients. Without it, anybody can download. |
| `WCR_RSA` | File of the private key. Without it, exchanges are not encrypted. |
| `WCR_RSA_PASS` | Password of the private key |

You can put these variables in a `.env` file, in the folder from which you start the server.
Do not publish this file.

On the client side, add `source=wcr <host>:1674` to the
[configuration](configuration.md#sources).

### With a web server

Serve the folder as it is. For a test:

```bash
cd ~/my-mirror
python3 -m http.server 8080
```

For real use, configure Apache, nginx or Caddy to serve this folder, with HTTPS. The clients
need `pkgs.list`, `checksum.hsh`, `register/` and `pkgs/`. Do not expose `backups/`. The client
line is `source=http https://<host>`.

### With Docker

The `hosting` folder contains a `docker-compose.yaml` that starts both kinds of server. To try it
with the example packages:

```bash
cd hosting
cp server.env.example server.env     # then change WCR_PASSWORD
docker compose up --build
```

HTTP is on port 8080 and WCR on port 1674. The other settings (ports, folder, HTTPS, community
hub) go in a `.env` file: copy `.env.example` and read its comments.

### The packages of the project

The `hosting/source` folder contains recipes for about forty common tools, such as `ripgrep`,
`nodejs` or `neovim`. One command downloads them, checks them and writes a mirror:

```bash
pip install -r hosting/mirror-server/requirements.txt
python3 hosting/source/wcrsource.py build ~/my-mirror ripgrep fzf
```

Without any package name, it builds them all, about 1 GB. To write a recipe, and to deploy a
public server automatically, read [hosting/README.md](../../hosting/README.md) and
[hosting/source/README.md](../../hosting/source/README.md) (French).

## Protect the server

### With the WCR protocol

1. Create the keys, in a folder that only you can read:

   ```bash
   wcrgenkey 'password-of-the-key'
   ```

   This writes `private.pem` and `public.pem` in the current folder.

2. Start the server with the private key and an access key:

   ```bash
   WCR_DIR=~/my-mirror \
   WCR_PASSWORD='admin-password' \
   WCR_ACCESS='access-key-for-clients' \
   WCR_RSA=private.pem \
   WCR_RSA_PASS='password-of-the-key' \
   wcrmirror
   ```

3. Give `public.pem` and the access key to your users, who follow
   [Protected sources](configuration.md#protected-sources). Never give `private.pem`.

### With a web server

A web server can ask for a **password**, for a **certificate** of each user, or for both. The access
key of the client is the password, and its user name is `wcr` unless the user chooses another one.
Always use HTTPS, or the password travels in clear.

If your server has a public name, a tool such as Caddy or certbot gets a certificate that every
computer already trusts. For a server of a local network, make the certificates yourself, on the
server, in a folder that only you can read:

```bash
wcrgencert server packages.lan 192.168.1.20    # every name and address the users will type
wcrgencert client ann                          # only if you ask for a certificate of each user
```

| File | For |
|------|-----|
| `server.pem`, `server.key` | The configuration of the web server |
| `ca.pem` | Every user, and the web server if it asks for certificates |
| `ann.pem`, `ann.key` | Ann only |
| `ca.key` | You only: whoever has it can make valid certificates |

Then, for example with nginx:

```nginx
server {
    listen 443 ssl;
    root /srv/my-mirror;

    ssl_certificate     /etc/wcr/server.pem;
    ssl_certificate_key /etc/wcr/server.key;

    # password: htpasswd -c /etc/wcr/users wcr
    auth_basic           "Packages";
    auth_basic_user_file /etc/wcr/users;

    # certificate of each user
    ssl_client_certificate /etc/wcr/ca.pem;
    ssl_verify_client      on;

    location ~ ^/(backups|temp)(/|$) { deny all; }
}
```

The Docker server of the project does all this with a few settings: `WCR_ACCESS` in `server.env`,
`COMPOSE_PROFILES=tls`, `HTTPS_CERTIFICATE` and `HTTPS_CLIENTS` in `.env`. The certificates go in
the `https` folder of `KEYS_DIR`.

## Manage the packages

`wcrmgr` connects to a running WCR server:

```bash
wcrmgr localhost                             # server without a key
wcrmgr --key=public.pem --secure my-host     # protected server
wcrmgr --port=1700 localhost                 # other port
```

It opens a prompt. Start with `connect` and the administrator password. `help` lists the
commands, and **Tab** completes their names.

### Add a package

You need the two files made by [`wcrpackager`](create-a-package.md#3-build).

In `wcrmgr`:

```text
>>> connect admin-password
✓ ok, session opened as administrator
[a1b2c3d4]>>> add_pkg temp/infos_greet_any_posix_1-0-0 temp/greet_any_posix_1-0-0.tar.gz
✓ ok
[a1b2c3d4]>>> list_packages
wizard_demo
greet

2 packages.
[a1b2c3d4]>>> write
✓ ok, 1 build of 1 package written
[a1b2c3d4]>>> disconnect
✓ ok, session closed
>>> quit
```

**Nothing is saved before `write`.** If you leave without it, your changes are lost. Paths
cannot contain spaces.

### Commands

| Command | Effect |
|---------|--------|
| `connect <password>` | Start a session as administrator |
| `user <access key>` | Start a session with the rights of a client |
| `list_packages` | Names of the packages |
| `get_pkg_listing <package>` | Variants of a package, each with its identifier |
| `get_pkg_metadata <package> <identifier>` | Description of a variant |
| `add_pkg <description> <archive>` | Add a variant |
| `new_pkg <package>` | Create a package without any variant |
| `remove_pkg <package> <identifier>` | Remove a variant |
| `purge_pkg <package>` | Remove a package and all its variants |
| `undo`, `redo` | Cancel or repeat the last change |
| `write` | Save the changes, and keep a copy of the previous state |
| `list_backups` | List the copies |
| `restore_backup <name>` | Go back to a copy. Takes effect at once, after saving the current state. |
| `list_sessions`, `switch_session [id]` | Work with several sessions |
| `disconnect` | End the session |
| `quit` | Leave |

The identifier is the long code at the end of each line of `get_pkg_listing`.

## Backups

Each `write` puts a copy in the `backups` folder of the mirror. To move the server or to keep
your own copy, stop it and copy the whole folder.

## Keep the server running

On Linux, a systemd service starts it with the computer. Adapt the user and the paths, and
put the variables in `/etc/wcrmirror.env`, readable by `root` only.

```ini
[Unit]
Description=WinConveyoR mirror
After=network.target

[Service]
User=wcr
EnvironmentFile=/etc/wcrmirror.env
ExecStart=/usr/local/bin/wcrmirror
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Open the port in your firewall, 1674 for the WCR protocol.
