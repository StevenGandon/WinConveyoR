import React, { createContext, useContext, useState, useEffect } from 'react';
import { AppSettings } from '../types';
import { DEFAULT_HUB_URL, setHubUrl } from '../services/api';

interface SettingsContextType {
  settings: AppSettings;
  updateSettings: (settings: Partial<AppSettings>) => void;
  toggleTheme: () => void;
  toggleContrast: () => void;
}

const defaultSettings: AppSettings = {
  theme: 'system',
  contrast: 'normal',
  fontSize: 16,
  reduceMotion: false,
  enableKeyboardShortcuts: true,
  showOutputPage: false,
  hubUrl: DEFAULT_HUB_URL,
};

const STORAGE_KEY = 'wcr_settings';

function loadSettings(): AppSettings {
  let settings = defaultSettings;
  try {
    settings = { ...defaultSettings, ...JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') };
  } catch { /* unreadable: back to the defaults */ }
  setHubUrl(settings.hubUrl);   // before the first page calls the hub
  return settings;
}

const SettingsContext = createContext<SettingsContextType | undefined>(undefined);

export const SettingsProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [settings, setSettings] = useState<AppSettings>(loadSettings);

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(settings));
    setHubUrl(settings.hubUrl);
  }, [settings]);

  useEffect(() => {
    const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
    const theme = settings.theme === 'system' ? (prefersDark ? 'dark' : 'light') : settings.theme;
    
    document.documentElement.classList.remove('light', 'dark');
    document.documentElement.classList.add(theme);

    if (settings.contrast === 'high') {
      document.documentElement.classList.add('high-contrast');
    } else {
      document.documentElement.classList.remove('high-contrast');
    }

    if (settings.reduceMotion) {
      document.documentElement.classList.add('reduce-motion');
    } else {
      document.documentElement.classList.remove('reduce-motion');
    }

    document.documentElement.style.fontSize = `${settings.fontSize}px`;

    const mediaQuery = window.matchMedia('(prefers-color-scheme: dark)');
    const handleChange = (e: MediaQueryListEvent) => {
      if (settings.theme === 'system') {
        document.documentElement.classList.remove('light', 'dark');
        document.documentElement.classList.add(e.matches ? 'dark' : 'light');
      }
    };

    mediaQuery.addEventListener('change', handleChange);
    return () => mediaQuery.removeEventListener('change', handleChange);
  }, [settings]);

  const updateSettings = (newSettings: Partial<AppSettings>) => {
    setSettings(prev => ({ ...prev, ...newSettings }));
  };

  const toggleTheme = () => {
    setSettings(prev => ({
      ...prev,
      theme: prev.theme === 'light' ? 'dark' : prev.theme === 'dark' ? 'system' : 'light',
    }));
  };

  const toggleContrast = () => {
    setSettings(prev => ({
      ...prev,
      contrast: prev.contrast === 'normal' ? 'high' : 'normal',
    }));
  };

  return (
    <SettingsContext.Provider value={{ settings, updateSettings, toggleTheme, toggleContrast }}>
      {children}
    </SettingsContext.Provider>
  );
};

export const useSettings = (): SettingsContextType => {
  const context = useContext(SettingsContext);
  if (context === undefined) {
    throw new Error('useSettings must be used within a SettingsProvider');
  }
  return context;
};
