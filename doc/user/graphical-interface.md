# Graphical interface

The desktop application does the same work as `wcr`, with a window.

![The Discover page](images/gui-discover.png)

## Install it

Take the file of your system on the
[releases page](https://github.com/StevenGandon/WinConveyoR/releases). It contains its own
`wcr`, so nothing else is needed.

| System | File | Then |
|--------|------|------|
| Windows | `WinConveyoR-GUI-windows-amd64-setup.exe` | Run it, then open **WinConveyoR** from the Start Menu. |
| Linux | `WinConveyoR-GUI-linux-amd64.AppImage` | `chmod +x` the file, then run it. It needs FUSE 2 (`libfuse2` on Debian and Ubuntu). |
| macOS (Apple silicon) | `WinConveyoR-GUI-macos-arm64.dmg` | Open it and drag **WinConveyoR** to Applications. |

The files are not signed by a paid certificate. Windows can show *Windows protected your PC*:
choose **More info**, then **Run anyway**. macOS refuses the first start: open **System
Settings > Privacy & Security** and choose **Open Anyway**.

The application and an installed `wcr` command share the same sources and the same packages.

### Run it from the source code

You need Git, Node.js 22 or later, and either an installed `wcr`
([Installation](installation.md)) or the library built from source.

```bash
git clone https://github.com/StevenGandon/WinConveyoR.git
cd WinConveyoR/gui
npm install
npm run electron:dev
```

The steps are the same on every system. The application uses, in this order:

1. The program named in the `WCR_CLI` environment variable.
2. The source code, if the library was [built](installation.md#build-from-source) in this folder.
   Python must then find the `libwconr` module, so activate the same `.venv` first.
3. The `wcr` command of your system.

To make the files of the table yourself:

```bash
bash scripts/cli/build_linux.sh     # or the script of your system, after scripts/lib
cd gui
npm run electron:build              # result in gui/dist-electron
npm run test:app                    # starts it and installs a package with it
```

## First screen

- **Sign in** if you have a [community hub account](community-hub.md).
- **Continue without account** opens the application at once. Everything works except
  sharing packages.

## Home

![The Home page](images/gui-home.png)

Start with **Check for updates**: it downloads the list of packages, like `wcr update`. The
page then shows how many packages are installed, how many can be upgraded, and your recent
actions. **Update all** upgrades everything.

## Discover

Type in the filter to find a package, then:

- **Info** shows the versions, architectures and systems, with a button to install a precise
  version.
- **Install** installs the package. If the package has options, a form opens first.
- The **sliders button** next to Install always opens the form, so that you can change the
  prefix or choose your own procedure.

![The install options](images/gui-install-options.png)

The fields are explained in [Install options and procedures](install-options.md).

## Community Hub

Find the packages shared by other users, install or download them, and share yours. See
[Community hub](community-hub.md).

## Installed

![The Installed page](images/gui-installed.png)

- **Check** compares the downloaded archive with the checksum of the source.
- **Upgrade** appears when a newer version exists.
- **Uninstall** removes the package at once, without asking for confirmation.

## Upgrades

The list of the packages that have a newer version, with a button for each and one for all.

## Settings

![The Settings page](images/gui-settings.png)

**Package sources** lists your sources, and lets you add, change (pencil) or remove one. A source
can have an access key, a user name and certificates: the form shows what its address can use, see
[Protected sources](configuration.md#protected-sources). A key means that an access key is set, a
badge that a certificate is. After a change, choose **Check for updates** on the Home page. **Community hub** holds the address of the
[hub](community-hub.md#where-the-hub-is).

| Setting | Choices |
|---------|---------|
| Theme | Light, dark or the same as the system |
| Contrast | Normal or high |
| Font size | From 12 to 20 pixels |
| Reduce motion | Fewer animations |
| Show output page | Adds an **Output** page with the raw messages of `wcr`. Useful when something fails. |

## Keyboard shortcuts

| Keys | Page |
|------|------|
| Alt+1 | Home |
| Alt+2 | Discover |
| Alt+3 | Community Hub |
| Alt+4 | Installed |
| Alt+5 | Upgrades |
| Alt+6 | Output |
| Alt+7 | Settings |
