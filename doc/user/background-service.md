# Background service

`wcr-daemon` runs jobs at regular intervals: check the packages, install the newer versions,
clean the cache. It also reacts when a file changes in a folder that a package watches. It is
optional.

Install it with the **daemon** component ([Installation](installation.md#before-you-start)),
and run `wcr update` once before you start it, because it uses the
[configuration of `wcr`](configuration.md).

## Start it

```console
$ wcr-daemon
2026-12-28 10:18:31 [daemon] started, running jobs every 60s.
2026-12-28 10:18:31 [integrity] checking 1 package(s)...
2026-12-28 10:18:31 [integrity] wizard_demo:1.0.0: OK
2026-12-28 10:18:31 [integrity] check complete.
```

The program stays in the foreground. Press Ctrl+C to stop it. To start it with your
session, see [below](#start-it-automatically).

| Option | Effect |
|--------|--------|
| `--once` | Do each job once, then stop. Useful with `cron` or the Windows Task Scheduler. |
| `--config FILE` | Use another settings file |
| `--version`, `--help` | Show the version or the help |

The messages also go to the file `daemon.log`, in the [cache folder](configuration.md#files-used-by-wcr).

## Settings

Without settings, the service only checks the packages, every 60 seconds. To change this,
create this file:

| System | File |
|--------|------|
| Linux, macOS | `/etc/wcr.d/daemon.conf` (administrator rights needed) |
| Windows | `%APPDATA%\wcr\daemon.conf` |

It is a JSON file. This example works every hour and also installs the updates:

```json
{
  "interval": 3600,
  "auto_verify": true,
  "auto_update": true,
  "auto_clean": false
}
```

| Setting | Effect | Default |
|---------|--------|---------|
| `interval` | Seconds between two rounds | `60` |
| `auto_verify` | Compare the downloaded archives with the checksums of the sources | `true` |
| `auto_update` | Refresh the lists and **install** the newer versions, without asking | `false` |
| `auto_clean` | Delete the downloaded archives from the cache | `false` |
| `auto_watch` | React to the changes in the [watched folders](#watched-folders) | `true` |
| `watch_interval` | Seconds between two looks at the watched folders | `2` |

Restart the service after a change. It refuses to start if a name or a value is wrong, and tells
you which one. With `auto_clean`, there is nothing left to compare, so
the check answers `not in cache`. This is not an error.

## Results of the check

| Message | Meaning |
|---------|---------|
| `OK` | The archive is intact |
| `MISMATCH` | The archive differs from the source. Uninstall the package and install it again. |
| `not in cache` | The archive is no longer on your computer |
| `cannot verify` | No source answered, or none knows this package |

## Watched folders

A package can ask to run a command when a file is added, modified or deleted in a folder. To see
which ones do, run `wcr integrations` and look for `watch`. The service must be running, but a
change made while it was stopped is not lost: it is handled at the next start.

```text
[watch] integration_demo:2.0.0: added hello.txt in /home/ann/.local/share/integration_demo/inbox
[watch] integration_demo:2.0.0: command ended with status 0
```

To turn this off, set `auto_watch` to `false`.

## Start it automatically

### Linux

Create `~/.config/systemd/user/wcr-daemon.service`. If you installed WinConveyoR as an
administrator, use `/usr/local/bin/wcr-daemon` in the `ExecStart` line.

```ini
[Unit]
Description=WinConveyoR background service

[Service]
ExecStart=%h/.local/bin/wcr-daemon
Restart=on-failure

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now wcr-daemon
journalctl --user -u wcr-daemon -f     # read its messages
```

### Windows

```bat
schtasks /Create /TN "WinConveyoR daemon" /TR "wcr-daemon.exe" /SC ONLOGON
```

If Windows does not find the program, write its full path. To remove the task:
`schtasks /Delete /TN "WinConveyoR daemon"`.
