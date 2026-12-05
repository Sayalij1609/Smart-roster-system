import { History } from 'lucide-react';
import PlaceholderPage from '../components/PlaceholderPage';

function AuditHistoryPage() {
  return (
    <PlaceholderPage
      title="Audit History"
      description="Chronological roster entry change tracking across CREATE, UPDATE, and DELETE snapshots will be implemented here."
      icon={History}
    />
  );
}

export default AuditHistoryPage;
