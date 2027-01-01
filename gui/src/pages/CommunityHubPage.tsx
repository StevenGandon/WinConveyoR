import { useState, useEffect, useCallback, useRef } from 'react';
import { Search, Package as PackageIcon, Download, Upload, X, AlertCircle, HardDrive, Trash2, FileText } from 'lucide-react';
import { toast } from 'sonner';
import { searchPackages, uploadPackage, downloadUrl, deletePackage, sourceUrl, PackageOut } from '../services/api';
import { useCli } from '../context/CliContext';
import type { InstallOptions, PackageOption } from '../context/CliContext';
import { usePackages } from '../context/PackageContext';
import { useAuth } from '../context/AuthContext';
import { logActivity } from '../services/activity';
import InstallOptionsDialog from '../components/install/InstallOptionsDialog';
import Header from '../components/layout/Header';
import Card from '../components/ui/Card';
import Button from '../components/ui/Button';
import Input from '../components/ui/Input';
import Badge from '../components/ui/Badge';

const DEBOUNCE_MS = 300;

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

// the exact build of the hub
const specOf = (pkg: PackageOut) => `${pkg.name}:${pkg.version}`;

const CommunityHubPage: React.FC = () => {
  const { token, user } = useAuth();
  const isAuthed = !!token && token !== 'anonymous';

  const [query, setQuery] = useState('');
  const [packages, setPackages] = useState<PackageOut[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<PackageOut | null>(null);
  const [showUpload, setShowUpload] = useState(false);

  // F29 — debounced search against the hub API, with loading/empty/error states.
  const fetchPackages = useCallback((q: string, signal: AbortSignal) => {
    setLoading(true);
    setError(null);
    searchPackages(q, signal)
      .then((list) => setPackages(list))
      .catch((e) => {
        if (signal.aborted) return;
        setError(e instanceof Error ? e.message : 'Failed to reach the hub');
      })
      .finally(() => {
        if (!signal.aborted) setLoading(false);
      });
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => fetchPackages(query, controller.signal), DEBOUNCE_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, fetchPackages]);

  const refresh = useCallback(() => {
    const controller = new AbortController();
    fetchPackages(query, controller.signal);
  }, [query, fetchPackages]);

  // F28 — the Download link is handled by Electron: tell the user where the file went
  useEffect(() => {
    // ?.() too: an old preload (Electron not restarted) has no onDownloadDone
    return window.electronAPI?.onDownloadDone?.(({ filename, path, state }) => {
      if (state === 'completed') toast.success(`${filename} downloaded`, { description: path });
      else toast.error(`Download of ${filename} ${state}`);
    });
  }, []);

  // F28 — install a built package: the hub serves it as a source of its own
  const { busy, runInstall, runOptions } = useCli();
  const { refreshInstalled } = usePackages();
  const [installing, setInstalling] = useState<{ pkg: PackageOut; options: PackageOption[] } | null>(null);

  const openInstall = async (pkg: PackageOut) => {
    const options = await runOptions(specOf(pkg), undefined, sourceUrl(pkg.id));
    if (options === null) return;
    setSelected(null);
    setInstalling({ pkg, options });
  };

  const handleInstall = async (opts: InstallOptions) => {
    if (!installing) return;
    const { pkg } = installing;
    setInstalling(null);
    const result = await runInstall(specOf(pkg), { ...opts, source: sourceUrl(pkg.id) });
    if (result.code !== 0) return;
    logActivity('installed', pkg.name, result.version);
    await refreshInstalled();
  };

  // Owner-only delete of a published package.
  const [deleting, setDeleting] = useState(false);
  const handleDelete = async (pkg: PackageOut) => {
    if (!token) return;
    setDeleting(true);
    try {
      await deletePackage(pkg.id, token);
      toast.success(`${pkg.name} removed`);
      setSelected(null);
      refresh();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Delete failed');
    } finally {
      setDeleting(false);
    }
  };

  return (
    <>
      <Header title="Community Hub" />
      <div className="p-6 space-y-4">
        <div className="flex items-center gap-3">
          <div className="flex-1">
            <Input
              fullWidth
              leftIcon={<Search size={16} />}
              placeholder="Search community packages..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <Button
            variant="primary"
            leftIcon={<Upload size={16} />}
            onClick={() => setShowUpload(true)}
          >
            Create
          </Button>
        </div>

        {error ? (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <div className="rounded-full bg-wc-danger-soft dark:bg-wc-danger-soft-dark p-4 mb-4">
              <AlertCircle size={32} className="text-wc-danger dark:text-wc-danger-dark" />
            </div>
            <h3 className="text-lg font-medium text-wc-fg dark:text-wc-fg-dark">
              Couldn't load the hub
            </h3>
            <p className="mt-1 text-sm text-wc-muted dark:text-wc-muted-dark max-w-sm whitespace-pre-line">
              {error}
            </p>
            <Button variant="outline" size="sm" className="mt-4" onClick={refresh}>
              Retry
            </Button>
          </div>
        ) : loading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {[0, 1, 2, 3, 4, 5].map((i) => (
              <Card key={i} className="flex flex-col">
                <div className="p-4 flex items-start space-x-3">
                  <div className="flex-shrink-0 w-10 h-10 rounded-lg bg-wc-surface dark:bg-wc-surface-dark animate-pulse" />
                  <div className="flex-1 min-w-0 space-y-2">
                    <div className="h-4 w-2/3 rounded bg-wc-surface dark:bg-wc-surface-dark animate-pulse" />
                    <div className="h-3 w-1/3 rounded bg-wc-surface dark:bg-wc-surface-dark animate-pulse" />
                  </div>
                </div>
              </Card>
            ))}
          </div>
        ) : packages.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-16 text-center">
            <div className="rounded-full bg-wc-accent-soft dark:bg-wc-accent-soft-dark p-4 mb-4">
              <Search size={32} className="text-wc-accent dark:text-wc-accent-bright" />
            </div>
            <h3 className="text-lg font-medium text-wc-fg dark:text-wc-fg-dark">
              {query.trim() ? 'No matching packages' : 'No packages published yet'}
            </h3>
            <p className="mt-1 text-sm text-wc-muted dark:text-wc-muted-dark max-w-sm">
              {query.trim()
                ? `Nothing matches "${query.trim()}".`
                : 'Be the first to publish one with Create.'}
            </p>
          </div>
        ) : (
          <>
            <p className="text-sm text-wc-muted dark:text-wc-muted-dark">
              {packages.length} package{packages.length !== 1 ? 's' : ''}
              {query.trim() ? ` matching "${query.trim()}"` : ' published'}
            </p>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {packages.map((pkg) => (
                <Card
                  key={pkg.id}
                  hoverable
                  onClick={() => setSelected(pkg)}
                  className="flex flex-col"
                >
                  <div className="p-4 flex items-start space-x-3">
                    <div className="flex-shrink-0 w-10 h-10 bg-wc-accent-soft dark:bg-wc-accent-soft-dark rounded-lg flex items-center justify-center">
                      <PackageIcon size={20} className="text-wc-accent dark:text-wc-accent-bright" />
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-base font-semibold text-wc-fg dark:text-wc-fg-dark truncate">
                          {pkg.name}
                        </h3>
                        <Badge variant="neutral" size="sm">v{pkg.version}</Badge>
                      </div>
                      <p className="text-xs text-wc-muted dark:text-wc-muted-dark mt-0.5 truncate">
                        {pkg.description || `${pkg.arch} · ${pkg.machine}`}
                      </p>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          </>
        )}
      </div>

      {selected && (
        <PackageDetail
          pkg={selected}
          canDelete={!!user && selected.owner_id === user.id}
          deleting={deleting}
          onClose={() => setSelected(null)}
          onDelete={() => handleDelete(selected)}
          installDisabled={busy}
          onInstall={() => openInstall(selected)}
        />
      )}

      {installing && (
        <InstallOptionsDialog
          packageName={installing.pkg.name}
          options={installing.options}
          onCancel={() => setInstalling(null)}
          onConfirm={handleInstall}
          onLoadOptions={(procedure) => runOptions(specOf(installing.pkg), procedure, sourceUrl(installing.pkg.id))}
        />
      )}

      {showUpload && (
        <UploadDialog
          isAuthed={isAuthed}
          username={user?.username ?? null}
          token={token}
          onClose={() => setShowUpload(false)}
          onUploaded={() => {
            setShowUpload(false);
            refresh();
          }}
        />
      )}
    </>
  );
};

// ---- Detail / download (F28) ----------------------------------------------

interface DetailProps {
  pkg: PackageOut;
  canDelete: boolean;
  deleting: boolean;
  onClose: () => void;
  onDelete: () => void;
  installDisabled: boolean;
  onInstall: () => void;
}

const PackageDetail: React.FC<DetailProps> = ({
  pkg, canDelete, deleting, onClose, onDelete, installDisabled, onInstall,
}) => (
  <div
    className="fixed inset-0 z-40 flex items-center justify-center bg-black/40 p-4"
    onClick={onClose}
  >
    <Card className="w-full max-w-lg" >
      <div onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between p-4 border-b border-wc-border dark:border-wc-border-dark">
          <div className="flex items-center space-x-3 min-w-0">
            <div className="flex-shrink-0 w-10 h-10 bg-wc-accent-soft dark:bg-wc-accent-soft-dark rounded-lg flex items-center justify-center">
              <PackageIcon size={20} className="text-wc-accent dark:text-wc-accent-bright" />
            </div>
            <div className="min-w-0">
              <h3 className="text-base font-semibold text-wc-fg dark:text-wc-fg-dark truncate">{pkg.name}</h3>
              <p className="text-xs text-wc-muted dark:text-wc-muted-dark">v{pkg.version}</p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1 rounded hover:bg-wc-surface dark:hover:bg-wc-surface-dark text-wc-muted dark:text-wc-muted-dark"
            aria-label="Close"
          >
            <X size={18} />
          </button>
        </div>

        <div className="p-4 space-y-3">
          {pkg.description && (
            <p className="text-sm text-wc-fg dark:text-wc-fg-dark">{pkg.description}</p>
          )}
          <div className="flex flex-wrap gap-2">
            <Badge variant={pkg.kind === 'built' ? 'success' : 'warning'} size="sm">{pkg.kind}</Badge>
            <Badge variant="info" size="sm">{pkg.arch}</Badge>
            <Badge variant="info" size="sm">{pkg.machine}</Badge>
            <Badge variant="neutral" size="sm">{formatSize(pkg.size)}</Badge>
          </div>
          {pkg.kind === 'built' && (
            <p className="text-xs text-wc-muted dark:text-wc-muted-dark">
              Shared by a member and not checked by the hub: its procedure runs on your computer.
            </p>
          )}
          {pkg.depends.length > 0 && (
            <div className="text-xs text-wc-muted dark:text-wc-muted-dark">
              <span className="font-medium">Depends: </span>{pkg.depends.join(', ')}
            </div>
          )}
          <div className="text-xs text-wc-muted dark:text-wc-muted-dark break-all space-y-1">
            <div className="inline-flex items-center gap-1">
              <HardDrive size={12} /> {pkg.archive_filename}
            </div>
            <div className="inline-flex items-center gap-1">
              <FileText size={12} /> {pkg.config_filename}
            </div>
          </div>
        </div>

        <div className="p-4 border-t border-wc-border dark:border-wc-border-dark flex items-center justify-between gap-2">
          <div>
            {canDelete && (
              <Button
                variant="danger"
                leftIcon={<Trash2 size={16} />}
                onClick={onDelete}
                disabled={deleting}
                isLoading={deleting}
              >
                Delete
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            <a href={downloadUrl(pkg.id)} download>
              <Button variant="outline" leftIcon={<Download size={16} />}>Download</Button>
            </a>
            {/* the span carries the tooltip: disabled buttons get no hover */}
            <span title={pkg.kind === 'built' ? undefined : 'Not built: download it and build it with wcrpackager'}>
              <Button
                variant="primary"
                leftIcon={<Download size={16} />}
                onClick={onInstall}
                disabled={pkg.kind !== 'built' || installDisabled}
                isLoading={installDisabled}
              >
                Install
              </Button>
            </span>
          </div>
        </div>
      </div>
    </Card>
  </div>
);

// ---- Upload dialog (F27) --------------------------------------------------

interface UploadProps {
  isAuthed: boolean;
  username: string | null;
  token: string | null;
  onClose: () => void;
  onUploaded: () => void;
}

// A package = an archive + a config manifest. The config's extension decides
// the kind (.json -> built, .yml/.yaml -> unbuilt); all metadata is parsed
// server-side, so the form only collects the two files.
function configKind(name: string): 'built' | 'unbuilt' | null {
  const lower = name.toLowerCase();
  if (lower.endsWith('.json')) return 'built';
  if (lower.endsWith('.yml') || lower.endsWith('.yaml')) return 'unbuilt';
  return null;
}

const UploadDialog: React.FC<UploadProps> = ({ isAuthed, token, onClose, onUploaded }) => {
  const [archive, setArchive] = useState<File | null>(null);
  const [config, setConfig] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const archiveInput = useRef<HTMLInputElement>(null);
  const configInput = useRef<HTMLInputElement>(null);

  const kind = config ? configKind(config.name) : null;
  const canSubmit = isAuthed && !!archive && !!config && !!kind && !submitting;

  const handleSubmit = async () => {
    if (!canSubmit || !token || !archive || !config) return;
    setSubmitting(true);
    const form = new FormData();
    form.append('archive', archive);
    form.append('config', config);
    try {
      const pkg = await uploadPackage(form, token);
      toast.success(`${pkg.name} v${pkg.version} published`);
      logActivity('source_added', pkg.name, `v${pkg.version}`);
      onUploaded();
    } catch (e) {
      toast.error(e instanceof Error ? e.message : 'Upload failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <Card className="w-full max-w-lg">
        <div onClick={(e) => e.stopPropagation()}>
          <div className="flex items-center justify-between p-4 border-b border-wc-border dark:border-wc-border-dark">
            <h3 className="text-base font-semibold text-wc-fg dark:text-wc-fg-dark">Share a package</h3>
            <button
              onClick={onClose}
              className="p-1 rounded hover:bg-wc-surface dark:hover:bg-wc-surface-dark text-wc-muted dark:text-wc-muted-dark"
              aria-label="Close"
            >
              <X size={18} />
            </button>
          </div>

          {!isAuthed ? (
            <div className="p-6 text-center space-y-2">
              <AlertCircle size={28} className="mx-auto text-wc-accent dark:text-wc-accent-bright" />
              <p className="text-sm text-wc-fg dark:text-wc-fg-dark">You need an account to publish.</p>
              <p className="text-xs text-wc-muted dark:text-wc-muted-dark">
                Sign out of guest mode and log in to share packages with the community.
              </p>
            </div>
          ) : (
            <div className="p-4 space-y-4">
              <p className="text-sm text-wc-muted dark:text-wc-muted-dark">
                Pick the archive and its config. Metadata is read from the config
                (<span className="font-mono text-xs">package.json</span> = built,
                {' '}<span className="font-mono text-xs">package.yml</span> = unbuilt).
              </p>
              <div>
                <label className="block text-sm font-medium text-wc-fg dark:text-wc-fg-dark mb-1">Archive</label>
                <input
                  ref={archiveInput}
                  type="file"
                  accept=".zip,.tar.gz,.tgz"
                  className="hidden"
                  onChange={(e) => setArchive(e.target.files?.[0] ?? null)}
                />
                <Button variant="outline" fullWidth leftIcon={<HardDrive size={16} />} onClick={() => archiveInput.current?.click()}>
                  {archive ? `${archive.name} (${formatSize(archive.size)})` : 'Choose archive...'}
                </Button>
                <p className="mt-1 text-xs text-wc-muted dark:text-wc-muted-dark">Accepted: .zip, .tar.gz</p>
              </div>
              <div>
                <label className="block text-sm font-medium text-wc-fg dark:text-wc-fg-dark mb-1">Config</label>
                <input
                  ref={configInput}
                  type="file"
                  accept=".json,.yml,.yaml"
                  className="hidden"
                  onChange={(e) => setConfig(e.target.files?.[0] ?? null)}
                />
                <Button variant="outline" fullWidth leftIcon={<FileText size={16} />} onClick={() => configInput.current?.click()}>
                  {config ? `${config.name} (${formatSize(config.size)})` : 'Choose config...'}
                </Button>
                {config && (
                  kind ? (
                    <p className="mt-1 text-xs text-wc-muted dark:text-wc-muted-dark">
                      Detected: <Badge variant={kind === 'built' ? 'success' : 'warning'} size="sm">{kind}</Badge>
                    </p>
                  ) : (
                    <p className="mt-1 text-xs text-wc-danger dark:text-wc-danger-dark">
                      Config must be .json (built) or .yml (unbuilt).
                    </p>
                  )
                )}
              </div>
            </div>
          )}

          {isAuthed && (
            <div className="p-4 border-t border-wc-border dark:border-wc-border-dark flex justify-end gap-2">
              <Button variant="ghost" onClick={onClose}>Cancel</Button>
              <Button
                variant="primary"
                onClick={handleSubmit}
                disabled={!canSubmit}
                isLoading={submitting}
                leftIcon={<Upload size={16} />}
              >
                Publish
              </Button>
            </div>
          )}
        </div>
      </Card>
    </div>
  );
};

export default CommunityHubPage;
