import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import { parseResult } from '../lib/cli';
import { Package } from '../types';

interface AvailablePackage {
  name: string;
  version: string;
}

interface InstalledPackage {
  name: string;
  version: string;
  is_dependency: boolean;
}

interface OutdatedPackage extends InstalledPackage {
  available: string;
}

interface PackageContextType {
  installedPackages: Package[];
  updatablePackages: Package[];
  availablePackages: AvailablePackage[];
  discoverQuery: string;
  setDiscoverQuery: (q: string) => void;
  refreshInstalled: () => Promise<void>;
  loadAvailable: () => Promise<void>;
}

// several versions of a package can be installed side by side
const specOf = (pkg: { name: string; version: string }) => `${pkg.name}:${pkg.version}`;

const PackageContext = createContext<PackageContextType | undefined>(undefined);

export const PackageProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [installed, setInstalled] = useState<InstalledPackage[]>([]);
  const [outdated, setOutdated] = useState<OutdatedPackage[]>([]);
  const [availablePackages, setAvailablePackages] = useState<AvailablePackage[]>([]);
  const [discoverQuery, setDiscoverQuery] = useState('');

  const refreshInstalled = useCallback(async () => {
    const api = window.electronAPI;
    if (!api) return;
    setInstalled(parseResult<InstalledPackage[]>(await api.listInstalled()) ?? []);
    // asks the sources: the page does not wait for it
    api.listOutdated().then(result => setOutdated(parseResult<OutdatedPackage[]>(result) ?? []));
  }, []);

  const loadAvailable = useCallback(async () => {
    if (!window.electronAPI) return;
    setAvailablePackages(parseResult<AvailablePackage[]>(await window.electronAPI.runSearch()) ?? []);
  }, []);

  useEffect(() => {
    refreshInstalled();
  }, [refreshInstalled]);

  const newVersions = new Map(outdated.map(pkg => [specOf(pkg), pkg.available]));
  const installedPackages: Package[] = installed.map(pkg => ({
    name: pkg.name,
    version: pkg.version,
    spec: specOf(pkg),
    isDependency: pkg.is_dependency,
    availableVersion: newVersions.get(specOf(pkg)),
    isUpdatable: newVersions.has(specOf(pkg)),
  }));
  const updatablePackages = installedPackages.filter(pkg => pkg.isUpdatable);

  return (
    <PackageContext.Provider
      value={{
        installedPackages, updatablePackages, availablePackages,
        discoverQuery, setDiscoverQuery, refreshInstalled, loadAvailable,
      }}
    >
      {children}
    </PackageContext.Provider>
  );
};

export const usePackages = (): PackageContextType => {
  const context = useContext(PackageContext);
  if (context === undefined) {
    throw new Error('usePackages must be used within a PackageProvider');
  }
  return context;
};
