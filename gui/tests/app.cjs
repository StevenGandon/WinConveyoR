// Drives the packaged application (after `electron-builder`) on its own system: it installs,
// checks and uninstalls a package of hosting/mirror-example with the wcr it contains.
const { _electron: electron } = require('playwright-core');
const assert = require('node:assert');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');

const OUTPUT = path.join(__dirname, '..', 'dist-electron');
const MIRROR = path.join(__dirname, '..', '..', 'hosting', 'mirror-example');
const PROGRAMS = {
  win32: 'win-unpacked/WinConveyoR.exe',
  linux: 'linux-unpacked/winconveyor-gui',
  darwin: 'mac-arm64/WinConveyoR.app/Contents/MacOS/WinConveyoR',
};
const MIRROR_PORT = 8080;
const ACTION_TIMEOUT = 60_000;

function serveMirror() {
  const server = http.createServer((request, response) => {
    const file = path.join(MIRROR, path.normalize(decodeURIComponent(request.url)));
    if (!file.startsWith(MIRROR) || !fs.existsSync(file) || !fs.statSync(file).isFile()) {
      response.writeHead(404).end();
      return;
    }
    fs.createReadStream(file).pipe(response);
  });
  return new Promise((resolve, reject) => {
    server.on('error', reject);
    server.listen(MIRROR_PORT, '127.0.0.1', () => resolve(server));
  });
}

// a home of its own: nothing of the user is read or changed
function userFolders(home) {
  const local = path.join(home, 'AppData', 'Local');
  const config = path.join(home, '.config', 'wcr');
  fs.mkdirSync(local, { recursive: true });
  fs.mkdirSync(config, { recursive: true });
  fs.writeFileSync(path.join(config, 'config'), `source=http http://localhost:${MIRROR_PORT}\n`);
  return {
    env: { HOME: home, USERPROFILE: home, LOCALAPPDATA: local },
    header: path.join(process.platform === 'win32' ? path.join(local, 'Programs') : path.join(home, '.local'),
      'include', 'wizard_demo.h'),
  };
}

async function drive(page, header) {
  page.setDefaultTimeout(ACTION_TIMEOUT);
  const menu = (name) => page.getByRole('button', { name }).first();

  await page.getByText('Continue without account').click();
  await page.getByRole('button', { name: 'Check for updates' }).click();
  await page.getByText('Sources synced').waitFor();

  await menu('Discover').click();
  await page.getByRole('button', { name: 'Install wizard_demo with options' }).click();
  await page.getByText('Binary directory').waitFor();       // read from the package
  await page.getByRole('dialog').getByRole('button', { name: 'Install', exact: true }).click();
  await page.getByText('wizard_demo installed').waitFor();
  assert(fs.existsSync(header), `${header} is not installed`);

  await menu('Installed').click();
  await page.getByRole('button', { name: 'Uninstall', exact: true }).click();
  await page.getByText('wizard_demo:1.0.0 uninstalled').waitFor();
  assert(!fs.existsSync(header), `${header} is still there`);
}

async function main() {
  // WCR_GUI: the application to drive, when it is installed
  const executablePath = process.env.WCR_GUI || path.join(OUTPUT, PROGRAMS[process.platform]);
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'wcr-gui-'));
  const { env, header } = userFolders(home);
  const server = await serveMirror();
  let app;
  let page;

  try {
    app = await electron.launch({
      executablePath,
      args: [`--user-data-dir=${path.join(home, 'interface')}`, ...(process.platform === 'linux' ? ['--no-sandbox'] : [])],
      timeout: ACTION_TIMEOUT,
    });
    // for the wcr that it runs only: Electron does not start in an incomplete Windows profile
    await app.evaluate((_electron, folders) => Object.assign(process.env, folders), env);
    console.log('The application is started.');
    page = await app.firstWindow({ timeout: ACTION_TIMEOUT });
    console.log('The window is open.');
    await drive(page, header);
    console.log('The packaged application installs and uninstalls a package.');
  } catch (error) {
    if (page) {
      await page.screenshot({ path: path.join(OUTPUT, 'failure.png') });
      console.error((await page.innerText('body')).slice(0, 2000));
    }
    throw error;
  } finally {
    await app?.close();
    server.close();
    server.closeAllConnections();
  }
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
