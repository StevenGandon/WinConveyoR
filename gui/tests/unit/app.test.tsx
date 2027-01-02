// The whole interface, used the way a person does, on a client and a hub that are fakes.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, it, vi } from 'vitest';
import App from '../../src/App';
import { getActivity } from '../../src/services/activity';
import { failure, fakeClient, fakeHub, ok } from './fakes';

const INSTALLED = [
  { name: 'tool', version: '1.9.0', is_dependency: false },
  { name: 'library', version: '1.0.0', is_dependency: true },
];
const OUTDATED = [{ ...INSTALLED[0], available: '1.10.0' }];
const AVAILABLE = [{ name: 'tool', version: '1.10.0' }, { name: 'editor', version: '2.0' }];
const SHARED = {
  id: 7, name: 'shared', version: '1.0', description: 'From a member', arch: 'any', machine: 'any', depends: ['library'],
  kind: 'built', owner_id: 1, archive_filename: 'shared.zip', config_filename: 'package.json', checksum: '', size: 2048,
  created_at: '2026-01-01T00:00:00Z',
};
const ME = { id: 1, username: 'grace', email: 'grace@example.com', full_name: null, created_at: '2026-01-01T00:00:00Z' };

const user = userEvent.setup({ delay: null });
const button = (name: string | RegExp) => screen.findByRole('button', { name });
const press = async (name: string | RegExp) => user.click(await button(name));

// the menu is on the left of every page
async function open(page: string) {
  await user.click((await screen.findAllByRole('button', { name: new RegExp(`^${page}`) }))[0]);
}

function start(token: string | null = 'anonymous') {
  if (token) localStorage.setItem('wcr_token', token);
  return render(<App />);
}

it('is used without an account', async () => {
  fakeClient();
  start(null);
  await press('Continue without account');
  expect(await screen.findByText('Guest')).toBeTruthy();
  await user.click(screen.getByTitle('Sign out'));
  expect(await button('Sign in')).toBeTruthy();
});

it('signs in, and explains a refusal', async () => {
  fakeClient();
  let refused = true;
  fakeHub({
    'POST /auth/login': () => refused ? { status: 401, body: { detail: 'Invalid credentials' } } : { body: { access_token: 'abc' } },
    'GET /users/me': { body: ME },
  });
  start(null);
  await user.type(await screen.findByLabelText('Email'), ME.email);
  await user.type(screen.getByLabelText('Password'), 'secret');
  await press('Sign in');
  expect(await screen.findByText('Invalid credentials')).toBeTruthy();
  refused = false;
  await press('Sign in');
  expect(await screen.findByText('grace')).toBeTruthy();
  expect(localStorage.getItem('wcr_token')).toBe('abc');
});

it('creates an account', async () => {
  fakeClient();
  const requests = fakeHub({
    'POST /auth/register': { status: 201, body: ME }, 'POST /auth/login': { body: { access_token: 'abc' } }, 'GET /users/me': { body: ME },
  });
  start(null);
  await press('Create one');
  await user.type(screen.getByLabelText('Username'), 'grace');
  await user.type(screen.getByLabelText('Email'), ME.email);
  await user.type(screen.getByLabelText('Password'), 'long enough');
  await user.type(screen.getByLabelText('Confirm password'), 'different');
  await press('Create account');
  expect(await screen.findByText('Passwords do not match')).toBeTruthy();
  expect(requests).toHaveLength(0);
  await user.clear(screen.getByLabelText('Confirm password'));
  await user.type(screen.getByLabelText('Confirm password'), 'long enough');
  await press('Create account');
  expect(await screen.findByText('grace')).toBeTruthy();
});

it('forgets a token that the hub refuses', async () => {
  fakeClient();
  fakeHub({ 'GET /users/me': { status: 401, body: { detail: 'Invalid token' } } });
  start('old');
  expect(await button('Sign in')).toBeTruthy();
  expect(localStorage.getItem('wcr_token')).toBeNull();
});

it('keeps the account while the hub cannot be reached', async () => {
  fakeClient();
  fakeHub({});
  start('abc');
  expect(await screen.findByText('Hub unreachable')).toBeTruthy();
  expect(localStorage.getItem('wcr_token')).toBe('abc');
});

it('shows, checks and removes the installed packages', async () => {
  const client = fakeClient({
    listInstalled: vi.fn(async () => ok(INSTALLED)),
    listOutdated: vi.fn(async () => ok(OUTDATED)),
    runCheck: vi.fn(async () => ({ ...ok({ match: 0, expected: 'aaa', actual: 'bbb' }), code: 1 })),
  });
  start();
  await open('Installed');
  expect(await screen.findByText('2 packages installed')).toBeTruthy();
  expect(screen.getByText(/v1\.9\.0.*v1\.10\.0 available/)).toBeTruthy();
  expect(screen.getByText(/dependency/)).toBeTruthy();

  await user.click(screen.getAllByRole('button', { name: 'Check' })[0]);
  expect(await screen.findByText('Hash mismatch')).toBeTruthy();
  expect(client.runCheck).toHaveBeenCalledWith('tool:1.9.0');

  client.listInstalled.mockResolvedValue(ok(INSTALLED.slice(1)));
  await user.click(screen.getAllByRole('button', { name: 'Uninstall' })[0]);
  expect(await screen.findByText('1 package installed')).toBeTruthy();
  expect(client.runUninstall).toHaveBeenCalledWith('tool:1.9.0');
  expect(getActivity()[0]).toMatchObject({ kind: 'uninstalled', name: 'tool', detail: '1.9.0' });
});

it('keeps a package that could not be removed, and says why', async () => {
  fakeClient({
    listInstalled: vi.fn(async () => ok(INSTALLED)),
    runUninstall: vi.fn(async () => failure('working\n[ERROR] library is needed by app\nend')),
  });
  start();
  await open('Installed');
  await user.click((await screen.findAllByRole('button', { name: 'Uninstall' }))[1]);
  expect(await screen.findByText('library is needed by app')).toBeTruthy();
  expect(screen.getByText('2 packages installed')).toBeTruthy();
  expect(getActivity()).toEqual([]);
});

it('upgrades one package or all of them', async () => {
  const client = fakeClient({ listInstalled: vi.fn(async () => ok(INSTALLED)), listOutdated: vi.fn(async () => ok(OUTDATED)) });
  start();
  await open('Upgrades');
  await press('Upgrade');
  await waitFor(() => expect(client.runUpgrade).toHaveBeenCalledWith('tool'));
  await waitFor(() => expect(getActivity()[0]).toMatchObject({ kind: 'updated', name: 'tool', detail: '1.10.0' }));
  client.listOutdated.mockResolvedValue(ok([]));
  await press('Upgrade all');
  expect(await screen.findByText('All up to date')).toBeTruthy();
  expect(client.runUpgrade).toHaveBeenLastCalledWith(undefined);
});

it('filters and installs an available package', async () => {
  const client = fakeClient({ runSearch: vi.fn(async () => ok(AVAILABLE)) });
  start();
  await open('Discover');
  expect(await screen.findByText('2 packages available')).toBeTruthy();
  await user.type(screen.getByPlaceholderText('Filter packages...'), 'TOO');
  expect(await screen.findByText('1 package matching "TOO"')).toBeTruthy();
  client.listInstalled.mockResolvedValue(ok([{ name: 'tool', version: '1.10.0', is_dependency: false }]));
  await press('Install');
  await waitFor(() => expect(client.runInstall).toHaveBeenCalledWith('tool', undefined));
  await waitFor(() => expect(getActivity()[0]).toMatchObject({ kind: 'installed', name: 'tool', detail: '1.10.0' }));
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Install' })).toBeNull());
});

it('asks the options of a package before installing it', async () => {
  const options = [
    { name: 'BIN', type: 'path', prompt: 'Binary directory', default: '${PREFIX}/bin' },
    { name: 'RIGHTS', type: 'mode', prompt: 'Permissions', default: '0755' },
  ];
  const client = fakeClient({ runSearch: vi.fn(async () => ok(AVAILABLE)), runOptions: vi.fn(async () => ok(options)) });
  start();
  await open('Discover');
  await press('Install editor with options');
  const dialog = within(await screen.findByRole('dialog'));
  const confirm = () => dialog.getByRole<HTMLButtonElement>('button', { name: 'Install' });
  const [bin, rights] = [dialog.getByDisplayValue('${PREFIX}/bin'), dialog.getByDisplayValue('0755')];

  fireEvent.change(rights, { target: { value: '9' } });
  expect(dialog.getByText(/Octal permissions/)).toBeTruthy();
  expect(confirm().disabled).toBe(true);
  fireEvent.change(rights, { target: { value: '0755' } });
  fireEvent.change(bin, { target: { value: '' } });
  expect(dialog.getByText('Required')).toBeTruthy();
  fireEvent.change(bin, { target: { value: '/opt/bin' } });
  await user.type(dialog.getByLabelText('Install prefix'), '/opt');
  await user.click(confirm());

  // the values left alone are computed by the client, from the prefix
  await waitFor(() => expect(client.runInstall).toHaveBeenCalledWith(
    'editor', { prefix: '/opt', values: { BIN: '/opt/bin' }, procedure: undefined }));
});

it('installs a version chosen in the list, for this system only', async () => {
  const client = fakeClient({
    runSearch: vi.fn(async () => ok(AVAILABLE)),
    runInfo: vi.fn(async () => ok([
      { version: '2.0', arch: 'any', machine: 'linux' }, { version: '1.0', arch: 'any', machine: 'any' },
      { version: '3.0', arch: 'any', machine: 'windows' }])),
  });
  start();
  await open('Discover');
  await user.click((await screen.findAllByRole('button', { name: 'Info' }))[1]);
  expect(await screen.findByText('3 Variants')).toBeTruthy();
  expect(screen.queryByRole('button', { name: 'Install editor 3.0' })).toBeNull();
  await press('Install editor 1.0');
  await waitFor(() => expect(client.runInstall).toHaveBeenCalledWith('editor:1.0', undefined));
});

it('installs, downloads and removes a package of the hub', async () => {
  const client = fakeClient();
  let packages = [SHARED];
  const requests = fakeHub({
    'GET /users/me': { body: ME },
    'GET /packages': () => ({ body: packages }),
    'DELETE /packages/7': { status: 204 },
  });
  start('abc');
  await open('Community Hub');
  await user.click(await screen.findByText('shared'));
  expect(await screen.findByText('2.0 KB')).toBeTruthy();
  expect(screen.getByRole('link', { name: 'Download' }).getAttribute('href')).toMatch(/\/packages\/7\/download$/);
  await press('Install');
  await user.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Install' }));
  await waitFor(() => expect(client.runInstall).toHaveBeenCalledWith(
    'shared:1.0', expect.objectContaining({ source: expect.stringMatching(/\/packages\/7\/source$/) })));

  await user.click(await screen.findByText('shared'));
  packages = [];
  await press('Delete');
  expect(await screen.findByText('No packages published yet')).toBeTruthy();
  expect(requests.find(request => request.method === 'DELETE')?.headers.Authorization).toBe('Bearer abc');
});

it('does not offer what the hub would refuse', async () => {
  fakeClient();
  fakeHub({ 'GET /packages': { body: [{ ...SHARED, kind: 'unbuilt' }] } });
  start();
  await open('Community Hub');
  await user.click(await screen.findByText('shared'));
  expect((await button('Install') as HTMLButtonElement).disabled).toBe(true);
  expect(screen.queryByRole('button', { name: 'Delete' })).toBeNull();
  // the title bar has one too
  await user.click((await screen.findAllByRole('button', { name: 'Close' })).pop()!);
  await press('Create');
  expect(await screen.findByText('You need an account to publish.')).toBeTruthy();
});

it('shares a package', async () => {
  fakeClient();
  const requests = fakeHub({
    'GET /users/me': { body: ME }, 'GET /packages': { body: [] }, 'POST /packages': { status: 201, body: SHARED },
  });
  const { container } = start('abc');
  await open('Community Hub');
  await press('Create');
  const [archive, config] = container.querySelectorAll<HTMLInputElement>('input[type=file]');
  expect((await button('Publish') as HTMLButtonElement).disabled).toBe(true);
  await user.upload(archive, new File(['x'], 'shared.zip'));
  await user.upload(config, new File(['{}'], 'package.json'));
  await press('Publish');
  expect(await screen.findByText('shared v1.0 published')).toBeTruthy();
  const form = requests.find(request => request.method === 'POST')?.body as FormData;
  expect((form.get('archive') as File).name).toBe('shared.zip');
  expect((form.get('config') as File).name).toBe('package.json');
});

it('offers to try again when the hub does not answer', async () => {
  fakeClient();
  let up = false;
  fakeHub({ 'GET /packages': () => { if (!up) throw new TypeError('Failed to fetch'); return { body: [SHARED] }; } });
  start();
  await open('Community Hub');
  expect(await screen.findByText('Failed to fetch')).toBeTruthy();
  up = true;
  await press('Retry');
  expect(await screen.findByText('shared')).toBeTruthy();
});

it('manages the sources of the client', async () => {
  const source = { url: 'http://one', proto: 'http', protected: true, encrypted: false };
  const client = fakeClient({ listSources: vi.fn(async () => ok([source])) });
  start();
  await open('Settings');
  expect(await screen.findByText('http://one')).toBeTruthy();
  await user.type(screen.getAllByLabelText('Address')[0], 'wcr://two');
  await user.type(screen.getByLabelText('Access key (optional)'), 'reader');
  await press('Add');
  await waitFor(() => expect(client.addSource).toHaveBeenCalledWith('wcr://two', { key: 'reader' }));
  await press('Remove http://one');
  await waitFor(() => expect(client.removeSource).toHaveBeenCalledWith('http://one'));
});

it('protects a source with certificates, then changes it', async () => {
  const source = { url: 'https://one', proto: 'http', protected: true, encrypted: false, user: 'me', ca: '/ca.pem', cert: null, cert_key: null };
  const client = fakeClient({ listSources: vi.fn(async () => ok([source])), pickCertificate: vi.fn(async () => '/picked.pem') });
  start();
  await open('Settings');
  await user.type((await screen.findAllByLabelText('Address'))[0], 'https://two');
  await press('Browse trusted certificate');
  await user.type(screen.getByLabelText('User name (optional)'), 'you');
  expect(screen.queryByLabelText('Server public key (optional)')).toBeNull();
  await press('Add');
  await waitFor(() => expect(client.addSource).toHaveBeenCalledWith('https://two', { user: 'you', ca: '/picked.pem' }));

  await press('Edit https://one');
  await press('Browse client certificate');
  await press('Clear trusted certificate');
  await user.click(screen.getByLabelText('Remove the access key'));
  await press('Save source');
  await waitFor(() => expect(client.setSource).toHaveBeenCalledWith('https://one', { ca: '', cert: '/picked.pem', key: '' }));
});

it('warns that http does not hide the key', async () => {
  fakeClient();
  start();
  await open('Settings');
  await user.type((await screen.findAllByLabelText('Address'))[0], 'http://one');
  await user.type(screen.getByLabelText('Access key (optional)'), 'reader');
  expect(screen.getByRole('note').textContent).toContain('Anyone on the network');
});

it('keeps the settings', async () => {
  fakeClient();
  const { unmount } = start();
  await open('Settings');
  await press('Dark');
  await press('High contrast');
  await press('Increase font size');
  expect(document.documentElement.className).toContain('dark');
  expect(document.documentElement.className).toContain('high-contrast');
  unmount();
  document.documentElement.className = '';
  start();
  await waitFor(() => expect(document.documentElement.className).toContain('high-contrast'));
  expect(document.documentElement.style.fontSize).toBe('17px');
});

it('opens a page with the keyboard, unless the setting forbids it', async () => {
  fakeClient();
  start();
  await screen.findByText('Guest');
  fireEvent.keyDown(window, { key: '4', altKey: true });
  expect(await screen.findByText('No packages installed')).toBeTruthy();
  await open('Settings');
  // the three switches: motion, shortcuts, output page
  await user.click(screen.getAllByRole('checkbox')[1]);
  fireEvent.keyDown(window, { key: '4', altKey: true });
  expect(screen.queryByText('No packages installed')).toBeNull();
});

it('shows what the client prints', async () => {
  localStorage.setItem('wcr_settings', JSON.stringify({ showOutputPage: true }));
  let print: (text: string) => void = () => {};
  fakeClient({ onCliOutput: vi.fn((callback) => { print = callback; return () => {}; }) });
  start();
  await open('Output');
  act(() => print('a line of the client'));
  expect(await screen.findByText(/a line of the client/)).toBeTruthy();
});

it('starts on damaged settings, and without Electron', async () => {
  localStorage.setItem('wcr_settings', '{');
  start();
  expect(await screen.findByText('Guest')).toBeTruthy();
});
