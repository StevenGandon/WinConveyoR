# Versions and system integration

- [Several versions at the same time](#several-versions-at-the-same-time)
- [What packages change in your system](#what-packages-change-in-your-system)
- [Environment variables and PATH](#environment-variables-and-path)
- [Shortcuts, services and watched folders](#shortcuts-services-and-watched-folders)
- [When two packages want the same thing](#when-two-packages-want-the-same-thing)

## Several versions at the same time

Install a second version next to the first one:

```console
$ wcr install integration_demo:1.0.0
$ wcr install integration_demo:2.0.0
$ wcr list
NAME              VERSION
integration_demo  1.0.0
integration_demo  2.0.0

2 packages installed.
```

The first version keeps the usual folders and commands. The others get a folder of their own,
and commands that end with their version:

| Version | Folder | Command |
|---------|--------|---------|
| Installed first (1.0.0) | `~/.local` | `integration-demo` |
| Installed next (2.0.0) | `~/.local/versions/integration_demo/2.0.0` | `integration-demo-2.0.0` |

Name the version when you remove one of them:

```console
$ wcr uninstall integration_demo
✗ Cannot remove 'integration_demo'.
    several versions of 'integration_demo' are installed, choose one:
      integration_demo:1.0.0
      integration_demo:2.0.0
$ wcr uninstall integration_demo:2.0.0
✓ integration_demo:2.0.0 removed
```

To **replace** a version instead of adding one, use `wcr upgrade`. With several versions
installed, it replaces the most recent.

## What packages change in your system

A package can register more than files: environment variables, folders in your `PATH`,
shortcuts, services, registry values on Windows. `wcr` tells you at the end of the
installation, and `wcr integrations` gives the details at any time:

```console
$ wcr install -y integration_demo
✓ integration_demo 2.0.0 installed from http://localhost:8080
  registered: env, path, shortcut, watch (details: wcr integrations integration_demo:2.0.0)
  open a new terminal to use the new variables.

$ wcr integrations
PACKAGE           VERSION  KIND      DETAILS
integration_demo  2.0.0    env       WCR_DEMO_HOME /home/ann/.local/share/integration_demo
integration_demo  2.0.0    path      /home/ann/.local/bin
integration_demo  2.0.0    shortcut  /home/ann/Desktop/wcr-WinConveyoR-Demo.desktop
...
```

Give a package name to see only this package: `wcr integrations integration_demo`.

| Kind | Meaning |
|------|---------|
| `env` | An environment variable |
| `path` | A folder added to your `PATH` |
| `registry` | A value in the Windows registry |
| `shortcut` | A shortcut in the application menu or on the desktop |
| `service` | A program that runs in the background |
| `watch` | A folder that `wcr-daemon` watches for the package |
| `launcher` | A `<command>-<version>` command, for a second version |

Everything is undone when you uninstall the package, or if its installation fails halfway.

## Environment variables and PATH

Open a **new** terminal after the installation. The variables of the terminals that are
already open do not change.

| System | Where they are stored |
|--------|-----------------------|
| Windows | The environment variables of your account |
| Linux, macOS | `~/.config/wcr/env.d`, one file for each package, loaded from `~/.profile` (and `~/.bash_profile` or `~/.zprofile`) |

`wcr` adds two lines to `~/.profile` the first time. On Linux, some desktops read this file only
when you open a session: if the new variables are missing, log out and back in, or run
`. ~/.profile`.

## Shortcuts, services and watched folders

- **Shortcuts** appear in the Start menu or the application menu, or on the desktop.
- **Services** start at once, then with your session on Linux (with the computer if you run
  `wcr` as `root`). On Windows, a package with a service must be installed from an
  administrator terminal. macOS is not supported: `wcr` skips the service with a warning.
- **Watched folders** need the [background service](background-service.md#watched-folders).

## When two packages want the same thing

The first package keeps it, and `wcr` warns you:

```text
! env 'WCR_DEMO_HOME' already belongs to another installed package, kept as is
```

This happens with two versions of the same package. To give the variable to the second one,
uninstall both and install first the version that you use most.
