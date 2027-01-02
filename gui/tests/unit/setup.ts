import { cleanup } from '@testing-library/react';
import { afterEach, vi } from 'vitest';

// the tests of Electron run without a window; matchMedia is not in jsdom
const page = typeof window !== 'undefined';

if (page) window.matchMedia = (query: string) => ({
  matches: false, media: query, onchange: null,
  addEventListener: () => {}, removeEventListener: () => {}, addListener: () => {}, removeListener: () => {},
  dispatchEvent: () => false,
});

afterEach(() => {
  vi.unstubAllEnvs();
  if (!page) return;
  cleanup();
  localStorage.clear();
  delete window.electronAPI;
  vi.useRealTimers();
});
