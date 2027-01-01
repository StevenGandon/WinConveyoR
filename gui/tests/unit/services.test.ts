import { describe, expect, it, vi } from 'vitest';
import { parseResult } from '../../src/lib/cli';
import { getActivity, logActivity, onActivityChange } from '../../src/services/activity';
import * as hub from '../../src/services/api';
import { fakeHub } from './fakes';

describe('hub', () => {
  it('sends the account and reads the answer', async () => {
    const requests = fakeHub({ 'POST /auth/login': { body: { access_token: 'abc', token_type: 'bearer' } } });
    expect((await hub.login('a@b.c', 'secret')).access_token).toBe('abc');
    expect(JSON.parse(requests[0].body as string)).toEqual({ email: 'a@b.c', password: 'secret' });
  });

  it('explains refusals', async () => {
    fakeHub({
      'POST /auth/login': { status: 401, body: { detail: 'Invalid credentials' } },
      'POST /auth/register': {
        status: 422, body: { detail: [{ loc: ['body', 'email'], msg: 'not valid' }, { msg: 'other' }] },
      },
      'GET /packages/1': { status: 500, body: {} },
    });
    await expect(hub.login('a@b.c', 'x')).rejects.toThrow('Invalid credentials');
    await expect(hub.register('a', 'b', 'c')).rejects.toThrow('email: not valid\n?: other');
    await expect(hub.getPackage(1)).rejects.toThrow('status 500');
  });

  it('explains an answer that is not JSON', async () => {
    fakeHub({ 'POST /auth/login': { status: 429, text: 'Too many requests' } });
    await expect(hub.login('a@b.c', 'x')).rejects.toThrow('Too many requests');
  });

  it('keeps the text of a search', async () => {
    const requests = fakeHub({ 'GET /packages': { body: [] } });
    await hub.searchPackages(' c++ & co ');
    await hub.searchPackages('  ');
    expect(new URL(requests[0].url).searchParams.get('q')).toBe('c++ & co');
    expect(new URL(requests[1].url).search).toBe('');
  });

  it('sends the token to upload and delete', async () => {
    const requests = fakeHub({ 'POST /packages': { status: 201, body: { id: 3 } }, 'DELETE /packages/3': { status: 204 } });
    expect((await hub.uploadPackage(new FormData(), 'abc')).id).toBe(3);
    await hub.deletePackage(3, 'abc');
    for (const request of requests) expect(request.headers.Authorization).toBe('Bearer abc');
    // the browser adds the boundary itself
    expect(requests[0].headers['Content-Type']).toBeUndefined();
  });

  it('explains why a package stays', async () => {
    fakeHub({ 'DELETE /packages/3': { status: 403, body: { detail: 'Not the package owner' } } });
    await expect(hub.deletePackage(3, 'abc')).rejects.toThrow('Not the package owner');
  });

  it('uses the address of the settings', () => {
    hub.setHubUrl(' https://hub.example.org/api/v1// ');
    expect(hub.sourceUrl(4)).toBe('https://hub.example.org/api/v1/packages/4/source');
    hub.setHubUrl('');
    expect(hub.downloadUrl(4)).toBe(`${hub.DEFAULT_HUB_URL}/packages/4/download`);
  });
});

describe('activity', () => {
  it('keeps the most recent actions first, up to a limit', () => {
    const listener = vi.fn();
    const stop = onActivityChange(listener);
    for (let i = 0; i < 60; i++) logActivity('installed', `tool${i}`, '1.0');
    expect(getActivity()).toHaveLength(50);
    expect(getActivity(1)[0]).toMatchObject({ kind: 'installed', name: 'tool59', detail: '1.0' });
    expect(listener).toHaveBeenCalledTimes(60);
    stop();
    logActivity('updated', 'tool');
    expect(listener).toHaveBeenCalledTimes(60);
  });

  it('survives a damaged storage', () => {
    localStorage.setItem('wcr_activity', '{');
    expect(getActivity()).toEqual([]);
  });
});

it('reads the result of the client', () => {
  expect(parseResult({ stdout: '[1]' })).toEqual([1]);
  expect(parseResult({ stdout: 'wcr: a message' })).toBeNull();
});
