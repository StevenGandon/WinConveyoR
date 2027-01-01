import React, { useCallback, useEffect, useState } from 'react';
import { BadgeCheck, KeyRound, Lock, Pencil, Trash2 } from 'lucide-react';
import { useCli } from '../../context/CliContext';
import type { Source } from '../../context/CliContext';
import Badge from '../ui/Badge';
import Button from '../ui/Button';
import Card, { CardContent, CardHeader, CardTitle } from '../ui/Card';
import SourceForm from './SourceForm';

const ICON = 'text-wc-muted dark:text-wc-muted-dark';

// Servers the packages come from: the same list as `wcr source`
const SourcesCard: React.FC = () => {
  const { busy, listSources, addSource, setSource, removeSource } = useCli();
  const [sources, setSources] = useState<Source[]>([]);
  const [edited, setEdited] = useState<string | null>(null);

  const refresh = useCallback(async () => setSources(await listSources()), [listSources]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const handleAdd = async (url: string, protection: SourceProtection) => {
    if (await addSource(url, protection) !== 0) return false;
    await refresh();
    return true;
  };

  const handleSave = async (url: string, protection: SourceProtection) => {
    if (Object.keys(protection).length > 0) {
      if (await setSource(url, protection) !== 0) return false;
      await refresh();
    }
    setEdited(null);
    return true;
  };

  const handleRemove = async (source: Source) => {
    if (await removeSource(source.url) === 0) await refresh();
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Package sources</CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="mb-4 divide-y divide-wc-border dark:divide-wc-border-dark">
          {sources.map(source => (
            <li key={source.url} className="py-2">
              <div className="flex items-center gap-3">
                <span className="min-w-0 flex-1 truncate font-mono text-sm text-wc-fg dark:text-wc-fg-dark">
                  {source.url}
                </span>
                {source.protected && <KeyRound size={14} aria-label="Access key" className={ICON} />}
                {source.encrypted && <Lock size={14} aria-label="Encrypted" className={ICON} />}
                {(source.ca || source.cert) && <BadgeCheck size={14} aria-label="Certificate" className={ICON} />}
                <Badge variant="neutral" size="sm">{source.proto}</Badge>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => setEdited(edited === source.url ? null : source.url)}
                  aria-label={`Edit ${source.url}`}
                  aria-expanded={edited === source.url}
                >
                  <Pencil size={14} />
                </Button>
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => handleRemove(source)}
                  disabled={busy}
                  aria-label={`Remove ${source.url}`}
                >
                  <Trash2 size={14} />
                </Button>
              </div>
              {edited === source.url && (
                <div className="py-3">
                  <SourceForm source={source} busy={busy} onSubmit={handleSave} onCancel={() => setEdited(null)} />
                </div>
              )}
            </li>
          ))}
        </ul>
        {!edited && <SourceForm busy={busy} onSubmit={handleAdd} />}
      </CardContent>
    </Card>
  );
};

export default SourcesCard;
