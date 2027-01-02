interface InstallOptions {
  prefix?: string;
  values?: Record<string, string>;
  source?: string;
  procedure?: string;
}

interface DownloadInfo {
  filename: string;
  path: string;
  state: 'completed' | 'cancelled' | 'interrupted';
}

interface ElectronAPI {
  machine: string;
  minimizeWindow: () => void;
  maximizeWindow: () => void;
  closeWindow: () => void;
  runUpdate: () => Promise<CliResult>;
  runInstall: (packageName: string, opts?: InstallOptions) => Promise<CliResult>;
  runOptions: (packageName: string, procedure?: string, source?: string) => Promise<CliResult>;
  pickProcedure: () => Promise<string | null>;
  runUninstall: (packageName: string) => Promise<CliResult>;
  listInstalled: () => Promise<CliResult>;
  listOutdated: () => Promise<CliResult>;
  listSources: () => Promise<CliResult>;
  addSource: (url: string, protection: SourceProtection) => Promise<CliResult>;
  setSource: (url: string, protection: SourceProtection) => Promise<CliResult>;
  pickCertificate: () => Promise<string | null>;
  removeSource: (url: string) => Promise<CliResult>;
  runSearch: (query?: string) => Promise<CliResult>;
  runInfo: (packageSpec: string) => Promise<CliResult>;
  runCheck: (packageSpec: string) => Promise<CliResult>;
  runUpgrade: (packageName?: string) => Promise<CliResult>;
  onCliOutput: (callback: (text: string) => void) => () => void;
  onDownloadDone: (callback: (info: DownloadInfo) => void) => () => void;
}

declare global {
  // parameters of `wcr source add` and `wcr source set`, "" removes one
  interface SourceProtection {
    key?: string;
    user?: string;
    pubkey?: string;    // files
    ca?: string;
    cert?: string;
    certKey?: string;
  }

  interface CliResult {
    code: number;
    stdout: string;   // result only
    output: string;   // with the messages
  }

  interface Window {
    electronAPI?: ElectronAPI;
  }
}

export {};
