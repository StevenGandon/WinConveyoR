# Community hub and accounts

The community hub is a place where users share packages. It is separate from the
[sources](configuration.md#sources): `wcr search` does not show its packages.

You need an account only to **share** a package. Anyone can search, download and install.

## Where the hub is

`wcr` and the graphical interface use the public hub, at `https://91.134.65.7/api/v1`. To use another
one:

- With `wcr`, set another address in the `WCR_API_URL` environment variable.
- In the graphical interface, open **Settings** and change the address in **Community hub**.

To run your own hub, you need Docker:

```bash
cd WinConveyoR/api
docker compose up
```

The service listens on port 8010: its address is `http://localhost:8010/api/v1`. Its interactive documentation is at
<http://localhost:8010/docs>. The provided settings are for a test on your computer: before
you open the service to others, change `SECRET_KEY` and the database password in
`docker-compose.yml`.

## Create an account

```console
$ wcr register
Username: ann
Email: ann@example.com
Password:
Confirm password:
Full name (optional):
wcr register: account created (ann).
```

The username has 3 to 50 characters and the password at least 8. In the graphical interface,
use **Create one** on the first screen.

## Sign in

```console
$ wcr login
Email: ann@example.com
Password:
wcr login: ok.
```

The session lasts 30 minutes by default. `wcr` keeps it in the file `~/.config/wcr/token`;
delete this file to sign out.

At the moment, being signed in is useful only in the graphical interface, which has its own
sign-in screen. None of the other `wcr` commands needs an account.

## Share a package

1. In the graphical interface, open **Community Hub** and choose **Create**.
2. **Choose archive**: a `.zip`, `.tar.gz` or `.tgz` file.
3. **Choose config**: the file that describes the package.
4. Choose **Publish**.

![Sharing a package](images/gui-hub-share.png)

Names and versions can contain letters, digits and `. _ + -`. There are two kinds of packages:

| Kind | Archive | Config |
|------|---------|--------|
| Built | The archive made by `wcrpackager` | The `infos_...` file made by `wcrpackager`, renamed with a `.json` extension |
| Unbuilt | Your files | The YAML file of the package (`.yml` or `.yaml`) |

[Create a package](create-a-package.md) explains how to make them. What you publish is
visible to everybody, so check that the archive contains no password or private file.

## Install a shared package

> The hub does not check the packages, and their procedure runs on your computer. Install only
> from people you trust.

Open the package and choose **Install**. The same options appear as on the Discover page, and
the package then behaves like any other: `wcr list` shows it and `wcr uninstall` removes it.

![A package of the hub](images/gui-hub-package.png)

With `wcr`, use the number of the package on the hub:

```bash
wcr install my_tool --source=https://91.134.65.7/api/v1/packages/12/source
```

`--source` uses this address for one command, without adding it to your sources. The dependencies
come from your usual sources when they have them, and otherwise from this address.

Only **built** packages can be installed this way. For an unbuilt one, choose **Download**, then
build it with [`wcrpackager`](create-a-package.md).

## Remove a package

Open your package and choose **Delete**. Only the owner sees this button.
