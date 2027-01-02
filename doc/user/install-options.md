# Install options and procedures

There are three ways to change how a package is installed: move everything with a **prefix**,
answer the **options** of the package, or replace its **procedure**.

## Change the prefix

```bash
wcr install --prefix="$HOME/apps" wizard_demo
```

The programs go to `~/apps/bin`, the headers to `~/apps/include`, and so on. Good to know:

- `--prefix DIR`, `--prefix=DIR` and `-p DIR` are the same.
- `~` works, and so does a relative path.
- Choose a folder in which you may write. For a system folder, use an administrator account.

Remember to add the `bin` folder of the new prefix to your `PATH`.

## Answer the options

A package can let you choose, for example, a folder, an owner or permissions. To see the
options without installing anything:

```console
$ wcr options wizard_demo
OPTION    TYPE  DEFAULT                             DESCRIPTION
BIN_DIR   path  /home/ann/.local/bin                Binary directory
DATA_DIR  path  /home/ann/.local/share/wizard_demo  Data directory
OWNER     user  ann                                 Owner of the installed files
BIN_MODE  mode  0755                                Binary permissions
```

| Type | Expected value | Example |
|------|----------------|---------|
| `path` | A folder or a file | `/opt/demo` |
| `user` | A user account that exists on this computer | `ann` |
| `mode` | Permissions, in octal | `0750` |
| `string` | Any text | `production` |

You can answer in three ways:

```bash
wcr install wizard_demo                                      # wcr asks each question
wcr install -y wizard_demo                                   # default values
wcr install --set=BIN_MODE=0700,DATA_DIR=/srv/demo wizard_demo   # your values
```

Separate the values of `--set` (or `-s`) with commas. A value can contain a comma, unless what
follows looks like another `NAME=`. Combine `--set` and `-y` to change some values and ask nothing:

```bash
wcr install -y --set=BIN_MODE=0700 wizard_demo
```

A wrong user or wrong permissions stop the installation:

```text
[ERROR] wizard: invalid user 'nobodyx' for option OWNER
```

An option name that the package does not know only gives a warning, so check the spelling.

To give the files to another user (`OWNER`), run `wcr` with administrator rights.

## Replace the procedure

The procedure is the list of steps that a package follows. You can use your own, for
example to put everything in a single folder:

```bash
wcr install --procedure=my_procedure.yaml wizard_demo
```

The file is either YAML, or a compiled `.WIZARD` file. Here is a complete example that works
with `wizard_demo`:

```yaml
wizard:
  version: 1

  options:
    - name: APP_DIR
      prompt: "Application folder"
      type: path
      default: "${PREFIX}/opt/wizard_demo"

  install:
    steps:
      - mkdir:
          path: ${PREFIX}/opt
      - mkdir:
          path: ${APP_DIR}
      - copy:
          from: wizard-demo
          to: ${APP_DIR}/wizard-demo
      - chmod_str:
          path: ${APP_DIR}/wizard-demo
          mode: 0755

  uninstall:
    steps:
      - remove:
          path: ${APP_DIR}/wizard-demo
      - rmdir:
          path: ${APP_DIR}
```

Always write the `uninstall` part: it is the one that `wcr uninstall` will use. All the steps
and variables are described in [Create a package](create-a-package.md#steps). A procedure
can run programs on your computer, so use only files that you trust.

## What `wcr` remembers

`wcr` saves the prefix, your answers and the procedure with the installed package.
`wcr uninstall` and `wcr upgrade` use them, so you do not have to repeat them:

```bash
wcr install -y --prefix="$HOME/apps" wizard_demo
wcr uninstall wizard_demo      # removes the files from ~/apps
```

## In the graphical interface

On the **Discover** page, the gear button next to **Install** opens the same choices. See
[Graphical interface](graphical-interface.md#discover).
