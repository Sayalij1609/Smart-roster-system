const STATUS_TONE_CLASSES = {
  active: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  approved: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  available: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  pending: 'border-amber-200 bg-amber-50 text-amber-800',
  used: 'border-sky-200 bg-sky-50 text-sky-700',
  'weekly off': 'border-indigo-200 bg-indigo-50 text-indigo-700',
  rejected: 'border-rose-200 bg-rose-50 text-rose-700',
  cancelled: 'border-slate-200 bg-slate-100 text-slate-600',
  expired: 'border-slate-200 bg-slate-100 text-slate-600',
  inactive: 'border-slate-200 bg-slate-100 text-slate-600',
  draft: 'border-amber-200 bg-amber-50 text-amber-800',
  published: 'border-emerald-200 bg-emerald-50 text-emerald-700',
  finalised: 'border-blue-200 bg-blue-50 text-blue-700',
  archived: 'border-slate-200 bg-slate-100 text-slate-700',
};

function MasterStatusBadge({ status }) {
  const normalized = typeof status === 'string' ? status.trim() : '';
  const toneClass =
    STATUS_TONE_CLASSES[normalized.toLowerCase()] ||
    'border-amber-200 bg-amber-50 text-amber-800';

  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${toneClass}`}
    >
      {normalized || 'Unknown'}
    </span>
  );
}

export default MasterStatusBadge;
