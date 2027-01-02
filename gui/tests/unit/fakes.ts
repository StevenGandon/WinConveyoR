// What surrounds the interface: the wcr client behind Electron, and the hub behind fetch.
import { vi } from 'vitest';

export const ok = (data: unknown = null): CliResult => {
  const text = typeof data === 'string' ? data : JSON.stringify(data);
  return { code: 0, stdout: text, output: text };
};
export const failure = (output: string, code = 1): CliResult => ({ code, stdout: '', output });

export function fakeClient(changes: Partial<NonNullable<Window['electronAPI']>> = {}) {
  const api = {
    machine: 'linux',
    minimizeWindow: vi.fn(),
    maximizeWindow: vi.fn(),
    closeWindow: vi.fn(),
    runUpdate: vi.fn(async () => ok()),
    runInstall: vi.fn(async () => ok('wcr install: installing tool 1.10.0 from http://source...')),
    runOptions: vi.fn(async () => ok([])),
    pickProcedure: vi.fn(async () => null),
    runUninstall: vi.fn(async () => ok()),
    listInstalled: vi.fn(async () => ok([])),
    listOutdated: vi.fn(async () => ok([])),
    listSources: vi.fn(async () => ok([])),
    addSource: vi.fn(async () => ok()),
    setSource: vi.fn(async () => ok()),
    pickCertificate: vi.fn(async () => null),
    removeSource: vi.fn(async () => ok()),
    runSearch: vi.fn(async () => ok([])),
    runInfo: vi.fn(async () => ok([])),
    runCheck: vi.fn(async () => ok()),
    runUpgrade: vi.fn(async () => ok()),
    onCliOutput: vi.fn(() => () => {}),
    onDownloadDone: vi.fn(() => () => {}),
    ...changes,
  };
  window.electronAPI = api;
  return vi.mocked(api);
}

export interface HubRequest {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: unknown;
}

type Answer = { status?: number; body?: unknown; text?: string };

// answers by "METHOD path", and the requests received
export function fakeHub(answers: Record<string, Answer | (() => Answer)>) {
  const requests: HubRequest[] = [];

  vi.stubGlobal('fetch', vi.fn(async (url: string, options: RequestInit = {}) => {
    const method = options.method ?? 'GET';
    requests.push({ method, url, headers: options.headers as Record<string, string> ?? {}, body: options.body });
    const found = answers[`${method} ${new URL(url).pathname.replace('/api/v1', '')}`];
    if (!found) throw new TypeError('Failed to fetch');
    const answer = typeof found === 'function' ? found() : found;
    const status = answer.status ?? 200;
    const body = status === 204 ? null : answer.text ?? JSON.stringify(answer.body ?? {});
    return new Response(body, { status, statusText: `status ${status}` });
  }));
  return requests;
}
