import { AlertCircle, CheckCircle2, Info, X } from 'lucide-react';

function MasterFeedbackBanner({ feedback, onDismiss }) {
  if (!feedback?.message) {
    return null;
  }

  const isError = feedback.type === 'error';
  const isInfo = feedback.type === 'info';

  const containerClass = isError
    ? 'border-rose-200 bg-rose-50 text-rose-800'
    : isInfo
      ? 'border-blue-200 bg-blue-50 text-blue-900'
      : 'border-emerald-200 bg-emerald-50 text-emerald-900';

  const iconClass = isError
    ? 'text-rose-600'
    : isInfo
      ? 'text-blue-600'
      : 'text-emerald-600';

  const Icon = isError ? AlertCircle : isInfo ? Info : CheckCircle2;

  return (
    <div
      role={isError ? 'alert' : 'status'}
      className={`flex items-start justify-between gap-3 rounded-xl border px-4 py-3 text-sm ${containerClass}`}
    >
      <div className="flex items-start gap-2.5">
        <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${iconClass}`} />
        <p className="leading-relaxed">{feedback.message}</p>
      </div>

      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notification"
          className="inline-flex h-6 w-6 shrink-0 cursor-pointer items-center justify-center rounded-md opacity-70 transition hover:bg-black/5 hover:opacity-100"
        >
          <X className="h-4 w-4" />
        </button>
      ) : null}
    </div>
  );
}

export default MasterFeedbackBanner;
