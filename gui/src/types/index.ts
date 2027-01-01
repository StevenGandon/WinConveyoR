export interface Package {
  name: string;
  version: string;
  spec: string;             // name:version, what the client expects
  isDependency: boolean;
  isUpdatable: boolean;
  availableVersion?: string;
}

export type ThemeMode = 'light' | 'dark' | 'system';
export type ContrastMode = 'normal' | 'high';

export interface AppSettings {
  theme: ThemeMode;
  contrast: ContrastMode;
  fontSize: number;
  reduceMotion: boolean;
  enableKeyboardShortcuts: boolean;
  showOutputPage: boolean;
  hubUrl: string;
}
