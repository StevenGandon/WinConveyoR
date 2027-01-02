# Quick start

This page takes you from a fresh installation to your first installed package. You need
`wcr` ([Installation](installation.md)) and a **source**, the server that provides
packages.

## 1. The source

`wcr` downloads packages from **sources**. A new installation uses the public one,
`https://91.134.65.7`: there is nothing to set.

If somebody gave you the address of another source, add it:

```bash
wcr source add https://packages.example.org     # a web address
wcr source add packages.example.org:1674        # a WCR server, which uses port 1674
```

If the server needs a key, see [Protected sources](configuration.md#protected-sources). To run
your own, see [Host a mirror](host-a-mirror.md).

## 2. Get the list of packages

```console
$ wcr update
✓ https://91.134.65.7
✓ Package lists updated.
```

## 3. Find a package

```console
$ wcr search rip
NAME     VERSION
ripgrep  16.0.0

1 package available.
```

The search looks for the text you type anywhere in the package names. The versions may be more
recent than on this page.

```console
$ wcr info ripgrep
VERSION  ARCH  MACHINE
16.0.0   x64   windows
16.0.0   x64   linux
15.2.0   x64   windows
15.2.0   x64   linux

4 variants of ripgrep. Details: wcr info ripgrep:16.0.0
```

## 4. Install it

```console
$ wcr install ripgrep
✓ ripgrep 16.0.0 installed from https://91.134.65.7
```

A bar shows the progress of the long downloads. **Ctrl+C** stops them.

Some packages ask questions. Press **Enter** to keep the value between brackets, or add `-y` to
accept them all.

## 5. Use it

```console
$ wcr list
NAME     VERSION
ripgrep  16.0.0

1 package installed.
```

Run `rg --version`. If the command is not found, see
[Troubleshooting](troubleshooting.md#an-installed-program-is-not-found).

## 6. Remove it

```console
$ wcr uninstall ripgrep
✓ ripgrep removed
```

## What next?

- [Everyday tasks](everyday-tasks.md) shows the commands you will use most.
- [Configuration](configuration.md) explains how to add other sources.
- [Create a package](create-a-package.md) if you want to share your own software.
