import { ChevronLeft, ChevronRight } from 'lucide-react';

function MasterPagination({
  page,
  totalPages,
  totalCount,
  hasPrevious,
  hasNext,
  loading,
  itemLabel = 'Records',
  onPageChange,
}) {
  return (
    <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-xs sm:flex-row sm:items-center sm:justify-between">
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-600 tabular-nums">
        <span>
          Page <strong className="font-semibold text-slate-900">{page}</strong>{' '}
          of{' '}
          <strong className="font-semibold text-slate-900">{totalPages}</strong>
        </span>
        <span aria-hidden="true" className="text-slate-300">
          |
        </span>
        <span>
          Total {itemLabel}:{' '}
          <strong className="font-semibold text-slate-900">{totalCount}</strong>
        </span>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => onPageChange(page - 1)}
          disabled={loading || !hasPrevious}
          className="inline-flex h-9 cursor-pointer items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <ChevronLeft className="h-4 w-4" />
          <span>Previous</span>
        </button>

        <button
          type="button"
          onClick={() => onPageChange(page + 1)}
          disabled={loading || !hasNext}
          className="inline-flex h-9 cursor-pointer items-center gap-1 rounded-lg border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
        >
          <span>Next</span>
          <ChevronRight className="h-4 w-4" />
        </button>
      </div>
    </section>
  );
}

export default MasterPagination;
