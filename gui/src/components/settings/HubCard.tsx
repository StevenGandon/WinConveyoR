import React, { useState } from 'react';
import { toast } from 'sonner';
import { useSettings } from '../../context/SettingsContext';
import { DEFAULT_HUB_URL } from '../../services/api';
import Button from '../ui/Button';
import Card, { CardContent, CardHeader, CardTitle } from '../ui/Card';
import Input from '../ui/Input';

// Address of the community hub: accounts, sharing and downloads
const HubCard: React.FC = () => {
  const { settings, updateSettings } = useSettings();
  const [url, setUrl] = useState(settings.hubUrl);

  const handleSave = (event: React.FormEvent) => {
    event.preventDefault();
    const address = url.trim() || DEFAULT_HUB_URL;
    setUrl(address);
    updateSettings({ hubUrl: address });
    toast.success('Community hub address saved');
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle>Community hub</CardTitle>
      </CardHeader>
      <CardContent>
        <form className="flex items-end gap-3" onSubmit={handleSave}>
          <div className="flex-1">
            <Input
              id="hub-url"
              fullWidth
              type="url"
              label="Address"
              placeholder={DEFAULT_HUB_URL}
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </div>
          <Button type="submit" variant="outline" disabled={url.trim() === settings.hubUrl}>Save</Button>
        </form>
      </CardContent>
    </Card>
  );
};

export default HubCard;
