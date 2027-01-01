const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  // as named in the packages
  machine: { win32: 'windows', darwin: 'macos' }[process.platform] ?? process.platform,

  minimizeWindow: () => ipcRenderer.send('minimize-window'),
  maximizeWindow: () => ipcRenderer.send('maximize-window'),
  closeWindow: () => ipcRenderer.send('close-window'),

  runUpdate: () => ipcRenderer.invoke('cli-update'),
  runInstall: (packageName, opts) => ipcRenderer.invoke('cli-install', packageName, opts),
  runOptions: (packageName, procedure, source) => ipcRenderer.invoke('cli-options', packageName, procedure, source),
  pickProcedure: () => ipcRenderer.invoke('pick-procedure'),
  runUninstall: (packageName) => ipcRenderer.invoke('cli-uninstall', packageName),
  listInstalled: () => ipcRenderer.invoke('cli-list-installed'),
  listOutdated: () => ipcRenderer.invoke('cli-list-outdated'),
  listSources: () => ipcRenderer.invoke('cli-list-sources'),
  addSource: (url, protection) => ipcRenderer.invoke('cli-add-source', url, protection),
  setSource: (url, protection) => ipcRenderer.invoke('cli-set-source', url, protection),
  pickCertificate: () => ipcRenderer.invoke('pick-certificate'),
  removeSource: (url) => ipcRenderer.invoke('cli-remove-source', url),
  runSearch: (query) => ipcRenderer.invoke('cli-search', query),
  runInfo: (packageSpec) => ipcRenderer.invoke('cli-info', packageSpec),
  runCheck: (packageSpec) => ipcRenderer.invoke('cli-check', packageSpec),
  runUpgrade: (packageName) => ipcRenderer.invoke('cli-upgrade', packageName),

  onDownloadDone: (callback) => {
    const handler = (_event, info) => callback(info);
    ipcRenderer.on('download-done', handler);
    return () => ipcRenderer.removeListener('download-done', handler);
  },
  onCliOutput: (callback) => {
    const handler = (_event, text) => callback(text);
    ipcRenderer.on('cli-output', handler);
    return () => ipcRenderer.removeListener('cli-output', handler);
  },
});
