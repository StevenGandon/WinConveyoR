// @vitest-environment node
// How Electron runs the wcr client.
import { chmodSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { expect, it, vi } from 'vitest';

vi.mock('electron', () => ({ app: { isPackaged: false } }));
// @ts-expect-error: the main process of Electron is plain JavaScript
const { sourceCommand, installArgs, optionsArgs, runCli } = await import('../../electron/cli.js');

it('gives the choices of the form to the client', () => {
  expect(installArgs('tool')).toEqual(['install', 'tool', '--yes']);
  expect(installArgs('tool:1.0', { prefix: '/opt/a b', procedure: 'p.yaml', source: 'http://s', values: { A: '1', B: 'x=y' } }))
    .toEqual(['install', 'tool:1.0', '--yes', '--source=http://s', '--prefix=/opt/a b', '--procedure=p.yaml', '--set=A=1,B=x=y']);
  expect(optionsArgs('tool', 'p.yaml', 'http://s')).toEqual(['options', 'tool', '--json', '--source=http://s', '--procedure=p.yaml']);
  expect(sourceCommand('add', 'http://s', {})).toEqual({ args: ['source', 'add', 'http://s'] });
  // the key is not in the arguments, that any user of the machine can list
  expect(sourceCommand('add', 'http://s', { key: 'secret' })).toEqual({ args: ['source', 'add', 'http://s', '--key=-'], input: 'secret\n' });
  expect(sourceCommand('set', 'https://s', { key: '', user: 'me', ca: '/a b.pem', cert: '/c', certKey: '' }))
    .toEqual({ args: ['source', 'set', 'https://s', '--user=me', '--ca=/a b.pem', '--cert=/c', '--cert-key=', '--key='] });
});

it.skipIf(process.platform === 'win32')('separates the result from the messages', async () => {
  const program = path.join(mkdtempSync(path.join(tmpdir(), 'wcr-')), 'wcr');
  writeFileSync(program, '#!/bin/sh\necho "$@"\necho problem >&2\nexit 3\n');
  chmodSync(program, 0o755);
  vi.stubEnv('WCR_CLI', program);
  const shown: string[] = [];
  const result = await runCli(['list', 'a b'], (text: string) => shown.push(text));
  expect(result).toMatchObject({ code: 3, stdout: '--no-ansi --no-color list a b\n' });
  expect(result.output).toContain('problem');
  expect(shown.join('')).toBe(result.output);
});

it.skipIf(process.platform === 'win32')('gives the key through the standard input', async () => {
  const program = path.join(mkdtempSync(path.join(tmpdir(), 'wcr-')), 'wcr');
  writeFileSync(program, '#!/bin/sh\nread key\necho "$key"\n');
  chmodSync(program, 0o755);
  vi.stubEnv('WCR_CLI', program);
  expect(await runCli(['source'], () => {}, 'secret\n')).toMatchObject({ code: 0, stdout: 'secret\n' });
});

it('explains that the client is missing', async () => {
  vi.stubEnv('WCR_CLI', path.join(tmpdir(), 'no-such-client'));
  const result = await runCli(['list'], () => {});
  expect(result.code).toBe(-1);
  expect(result.output).toContain('not found');
});
