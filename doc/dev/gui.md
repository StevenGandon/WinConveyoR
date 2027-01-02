# Graphical interface

An Electron application with React, TypeScript, Vite and Tailwind CSS.

## Run it

You need Node.js 22, and either an installed `wcr` or the [built library](build.md) with the
Python environment active.

```bash
cd gui
npm install
npm run electron:dev
```

| Command | Effect |
|---------|--------|
| `npm run electron:dev` | Start the application, with live reload of the pages |
| `npm run lint` | Check the style |
| `npm run build` | Check the types and build the pages |
| `npm run electron:build` | Make the installer of this system in `gui/dist-electron` |
| `npm run test:app` | Start the packaged application and install a package with it (after `electron:build`) |

`electron:build` includes the `wcr` of `dist/<system>/bin`, so
[build the client](build.md#library-and-programs) before.

## How it works

```text
page (React) -> window.electronAPI (preload.js) -> main.js -> cli.js -> wcr
```

| File | Role |
|------|------|
| `electron/cli.js` | Finds `wcr`, builds its arguments, runs it |
| `electron/main.js` | Window, and one handler for each action |
| `electron/preload.js` | The only functions that a page can call |
| `src/context/CliContext.tsx` | Runs the actions from the pages, reads the JSON, shows the messages |
| `src/context/PackageContext.tsx` | Available and installed packages |
| `src/context/SettingsContext.tsx` | Settings, kept in the local storage |
| `src/services/api.ts` | Requests to the [hub](hub-api.md) |
| `src/pages` | One file for each page |

`cli.js` takes the first `wcr` that exists: the `WCR_CLI` variable, the one shipped with the
application, the source code if the library is built, then the `PATH`.

## Add an action

1. Make sure `wcr` can do it and prints JSON if you need the result.
2. Add a handler in `electron/main.js`. Pass each value as its own argument, never as a text for a
   shell.
3. Expose it in `electron/preload.js`, and declare it in `src/electron.d.ts`.
4. Call it from `src/context/CliContext.tsx`, then from the page.

Pages have no access to Node.js (`contextIsolation`). Keep it that way: some of them show texts
written by strangers.
