import React, { useState } from 'react';
import { X } from 'lucide-react';
import type { Source } from '../../context/CliContext';
import Button from '../ui/Button';
import Input from '../ui/Input';

interface SourceFormProps {
  source?: Source;      // to change, undefined to add one
  busy: boolean;
  onSubmit: (url: string, protection: SourceProtection) => Promise<boolean>;
  onCancel?: () => void;
}

type Field = keyof SourceProtection;

const FILES: { name: Field; label: string; help: string }[] = [
  { name: 'ca', label: 'Trusted certificate', help: 'Certificate of the server, or of its authority, when the system does not know it (.pem).' },
  { name: 'cert', label: 'Client certificate', help: 'Shown to a server that asks who you are (.pem).' },
  { name: 'certKey', label: 'Client private key', help: 'Private key of the client certificate, without password (.pem).' },
  { name: 'pubkey', label: 'Server public key', help: 'Encrypts the exchanges with a wcr server (.pem).' },
];

// what the address can use: the same rules as `wcr source add`
function fieldsOf(url: string): Field[] {
  if (url.startsWith('https://')) return ['key', 'user', 'ca', 'cert', 'certKey'];
  if (url.startsWith('http://')) return ['key', 'user'];
  return ['key', 'pubkey'];
}

function valuesOf(source?: Source): Required<SourceProtection> {
  return {
    key: '',
    user: source?.user ?? '',
    pubkey: source?.pubkey ?? '',
    ca: source?.ca ?? '',
    cert: source?.cert ?? '',
    certKey: source?.cert_key ?? '',
  };
}

const SourceForm: React.FC<SourceFormProps> = ({ source, busy, onSubmit, onCancel }) => {
  const initial = valuesOf(source);
  const [url, setUrl] = useState(source?.url ?? '');
  const [values, setValues] = useState(initial);
  const [removeKey, setRemoveKey] = useState(false);
  const id = source ? `source-${source.url}` : 'source';
  const address = url.trim();
  const fields = fieldsOf(address);

  const change = (name: Field, value: string) => setValues(previous => ({ ...previous, [name]: value }));

  const browse = async (name: Field) => {
    const path = await window.electronAPI?.pickCertificate();
    if (path) change(name, path);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    // only what changed: the client keeps the rest, an empty value removes a setting
    const protection: SourceProtection = {};
    for (const name of fields) {
      if (values[name].trim() !== initial[name]) protection[name] = name === 'key' ? values.key : values[name].trim();
    }
    if (removeKey) protection.key = '';
    if (await onSubmit(address, protection) && !source) {
      setUrl('');
      setValues(initial);
    }
  };

  return (
    <form className="space-y-3" onSubmit={handleSubmit} aria-label={source ? `Settings of ${source.url}` : 'New source'}>
      <div className="flex flex-wrap items-end gap-3">
        {!source && (
          <Input
            id={`${id}-url`}
            label="Address"
            placeholder="https://packages.example.org"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
        )}
        <Input
          id={`${id}-key`}
          label="Access key (optional)"
          type="password"
          autoComplete="off"
          placeholder={source?.protected && !removeKey ? 'Unchanged' : ''}
          disabled={removeKey}
          value={removeKey ? '' : values.key}
          onChange={(e) => change('key', e.target.value)}
        />
        {fields.includes('user') && (
          <Input
            id={`${id}-user`}
            label="User name (optional)"
            placeholder="wcr"
            value={values.user}
            onChange={(e) => change('user', e.target.value)}
          />
        )}
      </div>
      {source?.protected && (
        <label className="flex items-center gap-2 text-sm text-wc-fg dark:text-wc-fg-dark">
          <input type="checkbox" checked={removeKey} onChange={(e) => setRemoveKey(e.target.checked)} />
          Remove the access key
        </label>
      )}
      {address.startsWith('http://') && (values.key || source?.protected) && !removeKey && (
        <p className="text-sm text-wc-danger dark:text-wc-danger-dark" role="note">
          Anyone on the network can read the access key sent to an http:// address. Prefer https://.
        </p>
      )}
      {address && FILES.filter(file => fields.includes(file.name)).map(({ name, label, help }) => (
        <div key={name}>
          <div className="flex items-end gap-2">
            <Input
              fullWidth
              id={`${id}-${name}`}
              label={`${label} (optional)`}
              value={values[name]}
              onChange={(e) => change(name, e.target.value)}
            />
            {values[name] && (
              <Button type="button" variant="ghost" size="sm" onClick={() => change(name, '')} aria-label={`Clear ${label.toLowerCase()}`}>
                <X size={14} />
              </Button>
            )}
            <Button type="button" variant="outline" size="sm" onClick={() => browse(name)} aria-label={`Browse ${label.toLowerCase()}`}>
              Browse
            </Button>
          </div>
          <p className="mt-1 text-xs text-wc-muted dark:text-wc-muted-dark">{help}</p>
        </div>
      ))}
      <div className="flex gap-2">
        <Button type="submit" variant="outline" disabled={busy || !address}>{source ? 'Save source' : 'Add'}</Button>
        {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
};

export default SourceForm;
