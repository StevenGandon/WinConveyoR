import React, { createContext, useContext, useState, useEffect, useCallback, useRef } from 'react';
import { toast } from 'sonner';
import { parseResult } from '../lib/cli';

interface InstallResult {
  code: number;
  version?: string;
}

export interface PackageOption {
  name: string;
  type: 'path' | 'user' | 'mode' | 'string';
  prompt: string;
  default: string;
}

export interface InstallOptions {
  prefix?: string;
  values?: Record<string, string>;
  source?: string;      // use this source only (package of the hub)
  procedure?: string;   // user procedure replacing the package one (F30)
}

export interface PackageVariant {
  version: string;
  arch: string;
  machine: string;
}

export interface HashCheck {
  match: number;      // 1 same, 0 different, -1 not in cache
  expected: string;
  actual: string;
}

export interface Source {
  url: string;
  proto: string;
  protected: boolean;
  encrypted: boolean;
  user?: string | null;
  pubkey?: string | null;     // files
  ca?: string | null;
  cert?: string | null;
  cert_key?: string | null;
}

interface CliContextType {
  log: string;
  busy: boolean;
  runUpdate: () => Promise<number>;
  runInstall: (packageSpec: string, opts?: InstallOptions) => Promise<InstallResult>;
  runOptions: (packageSpec: string, procedure?: string, source?: string) => Promise<PackageOption[] | null>;
  runUninstall: (packageSpec: string) => Promise<number>;
  runInfo: (packageName: string) => Promise<PackageVariant[]>;
  runCheck: (packageSpec: string) => Promise<HashCheck | null>;
  runUpgrade: (packageName?: string) => Promise<number>;
  listSources: () => Promise<Source[]>;
  addSource: (url: string, protection: SourceProtection) => Promise<number>;
  setSource: (url: string, protection: SourceProtection) => Promise<number>;
  removeSource: (url: string) => Promise<number>;
}

type Command = (api: NonNullable<Window['electronAPI']>) => Promise<CliResult>;

const NOT_RUN: CliResult = { code: -1, stdout: '', output: '' };
const NOT_IN_CACHE = -1;

const CliContext = createContext<CliContextType | undefined>(undefined);

// the most useful line of a failure, for the notification
function lastError(result: CliResult): string | undefined {
  const lines = result.output.split('\n').map(line => line.trim()).filter(Boolean);
  return lines.filter(line => line.startsWith('[ERROR]')).pop()?.replace('[ERROR] ', '') ?? lines.pop();
}

export const CliProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [log, setLog] = useState('');
  const [busy, setBusy] = useState(false);
  const running = useRef(false);

  useEffect(() => {
    const cleanup = window.electronAPI?.onCliOutput((text) => {
      setLog(prev => prev + text);
    });
    return () => cleanup?.();
  }, []);

  // one command at a time
  const run = useCallback(async (command: Command): Promise<CliResult> => {
    if (!window.electronAPI || running.current) return NOT_RUN;
    running.current = true;
    setBusy(true);
    setLog('');
    try {
      const result = await command(window.electronAPI);
      if (result.code !== 0) setLog(prev => prev + `\nExited with code ${result.code}`);
      return result;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);

  // the same, with a notification of the outcome
  const runNotified = useCallback(async (command: Command, success: string, failure: string): Promise<CliResult> => {
    const result = await run(command);
    if (result === NOT_RUN) return result;
    if (result.code === 0) toast.success(success);
    else toast.error(failure, { description: lastError(result) });
    return result;
  }, [run]);

  const runUpdate = useCallback(async () =>
    (await runNotified(api => api.runUpdate(), 'Sources synced', 'Failed to sync sources')).code, [runNotified]);

  const runInstall = useCallback(async (packageSpec: string, opts?: InstallOptions): Promise<InstallResult> => {
    const result = await runNotified(
      api => api.runInstall(packageSpec, opts), `${packageSpec} installed`, `Failed to install ${packageSpec}`);
    return { code: result.code, version: result.stdout.match(/installing \S+ (\S+) from/)?.[1] };
  }, [runNotified]);

  // fields the package asks before installing (null = package not found)
  const runOptions = useCallback(async (packageSpec: string, procedure?: string, source?: string): Promise<PackageOption[] | null> => {
    const result = await run(api => api.runOptions(packageSpec, procedure, source));
    const options = result.code === 0 ? parseResult<PackageOption[]>(result) : null;
    if (options === null && result !== NOT_RUN) {
      toast.error(`Cannot read install options of ${packageSpec}`, { description: lastError(result) });
    }
    return options;
  }, [run]);

  const runUninstall = useCallback(async (packageSpec: string) =>
    (await runNotified(api => api.runUninstall(packageSpec),
      `${packageSpec} uninstalled`, `Failed to uninstall ${packageSpec}`)).code, [runNotified]);

  const runInfo = useCallback(async (packageName: string) =>
    parseResult<PackageVariant[]>(await run(api => api.runInfo(packageName))) ?? [], [run]);

  // the status is 1 when the archive differs: the result is still there
  const runCheck = useCallback(async (packageSpec: string): Promise<HashCheck | null> => {
    const result = await run(api => api.runCheck(packageSpec));
    const check = parseResult<HashCheck>(result);
    if (check?.match === NOT_IN_CACHE) toast.info(`The archive of ${packageSpec} is no longer in the cache`);
    else if (!check && result !== NOT_RUN) toast.error(`Cannot check ${packageSpec}`, { description: lastError(result) });
    return check?.match === NOT_IN_CACHE ? null : check;
  }, [run]);

  const runUpgrade = useCallback(async (packageName?: string) =>
    (await runNotified(
      api => api.runUpgrade(packageName),
      packageName ? `${packageName} updated` : 'Packages updated',
      packageName ? `Failed to update ${packageName}` : 'Update failed')).code, [runNotified]);

  const listSources = useCallback(async () =>
    parseResult<Source[]>(await run(api => api.listSources())) ?? [], [run]);

  const addSource = useCallback(async (url: string, protection: SourceProtection) =>
    (await runNotified(api => api.addSource(url, protection), `${url} added`, `Failed to add ${url}`)).code, [runNotified]);

  const setSource = useCallback(async (url: string, protection: SourceProtection) =>
    (await runNotified(api => api.setSource(url, protection), `${url} changed`, `Failed to change ${url}`)).code, [runNotified]);

  const removeSource = useCallback(async (url: string) =>
    (await runNotified(api => api.removeSource(url), `${url} removed`, `Failed to remove ${url}`)).code, [runNotified]);

  return (
    <CliContext.Provider value={{
      log, busy, runUpdate, runInstall, runOptions, runUninstall, runInfo, runCheck, runUpgrade,
      listSources, addSource, setSource, removeSource,
    }}>
      {children}
    </CliContext.Provider>
  );
};

export const useCli = (): CliContextType => {
  const context = useContext(CliContext);
  if (context === undefined) {
    throw new Error('useCli must be used within a CliProvider');
  }
  return context;
};
