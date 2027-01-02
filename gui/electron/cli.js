// Runs the wcr command line client: every operation of the interface goes through it.
import { app } from 'electron';
import { spawn } from 'child_process';
import fs from 'fs';
import path, { dirname } from 'path';
import { fileURLToPath } from 'url';

const PROJECT_ROOT = path.resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const WINDOWS = process.platform === 'win32';
const EXE = WINDOWS ? 'wcr.exe' : 'wcr';
const PYTHON = WINDOWS ? 'python' : 'python3';
const LIBRARIES = {
  win32: 'dist/windows-amd64/lib/libwconr.dll',
  darwin: 'dist/macos-arm64/lib/libwconr.dylib',
  linux: 'dist/linux-amd64/lib/libwconr.so',
};

// [program, first arguments]
function findCli() {
  if (process.env.WCR_CLI) return [process.env.WCR_CLI, []];

  const bundled = path.join(process.resourcesPath, 'bin', EXE);
  if (app.isPackaged && fs.existsSync(bundled)) return [bundled, []];

  // from sources, as soon as the library is built for this system
  const library = path.join(PROJECT_ROOT, LIBRARIES[process.platform] ?? '');
  const entry = path.join(PROJECT_ROOT, 'cli', 'main.py');
  if (!app.isPackaged && fs.existsSync(library) && fs.existsSync(entry)) return [PYTHON, [entry]];

  return [EXE, []];   // installed on the system
}

// stdout is the result (JSON for the commands that return data), output is everything the user can read
export function runCli(args, onOutput, input) {
  return new Promise((resolve) => {
    const [program, prefix] = findCli();
    // no terminal behind: without input, stdin is closed so that no question can block
    const child = spawn(program, [...prefix, '--no-ansi', '--no-color', ...args], {
      stdio: [input === undefined ? 'ignore' : 'pipe', 'pipe', 'pipe'],
      windowsHide: true,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
    });
    child.stdin?.on('error', () => {});   // the client ended before reading it
    child.stdin?.end(input);
    let stdout = '';
    let output = '';

    child.stdout.setEncoding('utf8');
    child.stderr.setEncoding('utf8');
    child.stdout.on('data', (text) => {
      stdout += text;
      output += text;
      onOutput(text);
    });
    child.stderr.on('data', (text) => {
      output += text;
      onOutput(text);
    });
    child.on('close', (code) => resolve({ code: code ?? -1, stdout, output }));
    child.on('error', (err) => {
      const message = err.code === 'ENOENT'
        ? `${program} not found: install the WinConveyoR command line client, or set WCR_CLI to its path.\n`
        : `${err.message}\n`;
      onOutput(message);
      resolve({ code: -1, stdout: '', output: message });
    });
  });
}

// install options of the form -> parameters of the client
export function installArgs(packageSpec, opts) {
  const args = ['install', packageSpec, '--yes'];
  const values = Object.entries(opts?.values ?? {}).map(([name, value]) => `${name}=${value}`);

  if (opts?.source) args.push(`--source=${opts.source}`);
  if (opts?.prefix) args.push(`--prefix=${opts.prefix}`);
  if (opts?.procedure) args.push(`--procedure=${opts.procedure}`);
  if (values.length > 0) args.push(`--set=${values.join(',')}`);
  return args;
}

// fields of the package, or of the user procedure replacing it (F30)
export function optionsArgs(packageSpec, procedure, source) {
  const args = ['options', packageSpec, '--json'];

  if (source) args.push(`--source=${source}`);
  if (procedure) args.push(`--procedure=${procedure}`);
  return args;
}

const SOURCE_PARAMETERS = { user: 'user', pubkey: 'pubkey', ca: 'ca', cert: 'cert', certKey: 'cert-key' };

// action: add, set. The key goes through the standard input, the list of processes shows the arguments to everyone
export function sourceCommand(action, url, protection) {
  const args = ['source', action, url];

  for (const [name, parameter] of Object.entries(SOURCE_PARAMETERS)) {
    if (protection?.[name] !== undefined) args.push(`--${parameter}=${protection[name]}`);
  }
  if (protection?.key) return { args: [...args, '--key=-'], input: `${protection.key}\n` };
  if (protection?.key !== undefined) args.push('--key=');
  return { args };
}
