import { app, BrowserWindow, ipcMain, dialog, session } from 'electron';
import path, { dirname } from 'path';
import { fileURLToPath } from 'url';
import fs from 'fs';
import { installArgs, optionsArgs, runCli, sourceCommand } from './cli.js';

if (process.platform === 'linux') {
  app.disableHardwareAcceleration();
}

const __filename = fileURLToPath(import.meta.url);
const __dirname = dirname(__filename);

const ICON = app.isPackaged
  ? path.join(process.resourcesPath, 'icon.png')
  : path.join(__dirname, '..', '..', 'assets', 'icon.png');

let mainWindow;

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 800,
    minWidth: 940,
    minHeight: 600,
    icon: ICON,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      preload: path.join(__dirname, 'preload.js')
    },
    titleBarStyle: 'hidden',
    frame: false,
    show: true
  });

  if (app.isPackaged) {
    mainWindow.loadFile(path.join(__dirname, '..', 'dist', 'index.html'));
  } else {
    mainWindow.loadURL(process.env.WCR_GUI_URL ?? 'http://localhost:5173');
  }

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

const showOutput = (text) => mainWindow?.webContents.send('cli-output', text);
const cli = (...args) => runCli(args, showOutput);

function runSource(action, url, protection) {
  const { args, input } = sourceCommand(action, url, protection);
  return runCli(args, showOutput, input);
}

async function pickFile(title, name, extensions) {
  const result = await dialog.showOpenDialog(mainWindow, {
    title,
    properties: ['openFile'],
    filters: [{ name, extensions }, { name: 'All files', extensions: ['*'] }],
  });
  return result.canceled ? null : result.filePaths[0];
}

app.setName('WinConveyoR');
if (process.platform === 'win32') {
  app.setAppUserModelId('com.winconveyor.app');
}

// <Downloads>/name, or name (1).ext, name (2).ext... if it already exists
function uniqueDownloadPath(filename) {
  const dir = app.getPath('downloads');
  const ext = path.extname(filename);
  const base = path.basename(filename, ext);
  let candidate = path.join(dir, filename);

  for (let i = 1; fs.existsSync(candidate); i++) {
    candidate = path.join(dir, `${base} (${i})${ext}`);
  }
  return candidate;
}

// F28: files downloaded from the hub (<a download>) -> notify the page when done
function watchDownloads() {
  session.defaultSession.on('will-download', (_event, item) => {
    // save straight into Downloads: the "save as" dialog can open hidden behind the
    // frameless window (WSLg), leaving the download pending forever
    item.setSavePath(uniqueDownloadPath(item.getFilename()));
    console.log(`[download] ${item.getURL()} -> ${item.getSavePath()}`);
    item.once('done', (_e, state) => {
      console.log(`[download] ${item.getFilename()}: ${state}`);
      mainWindow?.webContents.send('download-done', {
        filename: item.getFilename(),
        path: item.getSavePath(),
        state,
      });
    });
  });
}

app.whenReady().then(() => {
  watchDownloads();
  createWindow();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

app.on('activate', () => {
  if (mainWindow === null) {
    createWindow();
  }
});

ipcMain.on('minimize-window', () => {
  mainWindow?.minimize();
});

ipcMain.on('maximize-window', () => {
  if (mainWindow?.isMaximized()) {
    mainWindow.unmaximize();
  } else {
    mainWindow?.maximize();
  }
});

ipcMain.on('close-window', () => {
  mainWindow?.close();
});

ipcMain.handle('cli-update', () => cli('update'));
ipcMain.handle('cli-install', (_event, spec, opts) => cli(...installArgs(spec, opts)));
ipcMain.handle('cli-options', (_event, spec, procedure, source) => cli(...optionsArgs(spec, procedure, source)));
ipcMain.handle('pick-procedure', () => pickFile('Choose an install procedure', 'Install procedure', ['yaml', 'yml', 'WIZARD']));
ipcMain.handle('pick-certificate', () => pickFile('Choose a certificate or a key', 'Certificate or key', ['pem', 'crt', 'cer', 'key']));
ipcMain.handle('cli-uninstall', (_event, spec) => cli('uninstall', spec));
ipcMain.handle('cli-list-installed', () => cli('list', '--json'));
ipcMain.handle('cli-list-outdated', () => cli('outdated', '--json'));
ipcMain.handle('cli-search', (_event, query) => cli('search', ...(query ? [query] : []), '--json'));
ipcMain.handle('cli-info', (_event, spec) => cli('info', spec, '--json'));
ipcMain.handle('cli-check', (_event, spec) => cli('check', spec, '--json'));
ipcMain.handle('cli-upgrade', (_event, name) => cli('upgrade', ...(name ? [name] : [])));
ipcMain.handle('cli-list-sources', () => cli('source', 'list', '--json'));
ipcMain.handle('cli-add-source', (_event, url, protection) => runSource('add', url, protection));
ipcMain.handle('cli-set-source', (_event, url, protection) => runSource('set', url, protection));
ipcMain.handle('cli-remove-source', (_event, url) => cli('source', 'remove', url));
