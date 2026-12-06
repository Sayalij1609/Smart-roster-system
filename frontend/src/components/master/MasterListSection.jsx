import { AlertCircle, Loader2, Plus, RefreshCw } from 'lucide-react';
import MasterPagination from './MasterPagination';

function MasterListSection({
  title,
  subtitle,
  icon: Icon,
  addLabel,
  onAdd,
  onRefresh,
  filters = null,
  loading = false,
  error = null,
  items = [],
  pagination,
  itemLabel = 'Records',
  hasActiveFilters = false,
  onClearFilters = null,
  onPageChange,
  emptyTitle = 'No records found',
  emptyDescription = 'Add your first record to get started.',
  children,
}) {
  return (
    <div className="space-y-4">
      <section className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-xs">
        <div className="flex flex-col gap-3 border-b border-slate-200/80 bg-gradient-to-r from-white to-sky-50/40 px-5 py-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-3">
            {Icon ? (
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-blue-200/80 bg-blue-50 text-blue-600 shadow-2xs">
                <Icon className="h-5 w-5" />
              </div>
            ) : null}
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-base font-bold text-slate-900">
                  {title}
                </h2>
                <span className="inline-flex items-center rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 font-mono text-xs font-semibold text-sky-700 tabular-nums">
                  {pagination?.totalCount ?? items.length} total
                </span>
              </div>
              {subtitle ? (
                <p className="mt-0.5 text-sm text-slate-500">{subtitle}</p>
              ) : null}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {onRefresh ? (
              <button
                type="button"
                onClick={onRefresh}
                disabled={loading}
                className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 text-sm font-medium text-slate-700 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700 disabled:cursor-not-allowed disabled:opacity-50"
              >
                <RefreshCw
                  className={`h-4 w-4 ${loading ? 'animate-spin' : ''}`}
                />
                <span>Refresh</span>
              </button>
            ) : null}

            {onAdd ? (
              <button
                type="button"
                onClick={onAdd}
                className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 text-sm font-semibold text-white shadow-xs shadow-blue-600/20 transition hover:from-blue-700 hover:to-indigo-700"
              >
                <Plus className="h-4 w-4" />
                <span>{addLabel}</span>
              </button>
            ) : null}
          </div>
        </div>

        {filters ? (
          <div className="border-b border-slate-200 bg-slate-50/70 px-5 py-3.5">
            {filters}
          </div>
        ) : null}

        {loading && items.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2.5 px-6 py-14 text-slate-500">
            <Loader2 className="h-6 w-6 animate-spin text-blue-600" />
            <p className="text-sm font-medium">
              Loading {itemLabel.toLowerCase()}...
            </p>
          </div>
        ) : error ? (
          <div className="p-6">
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 px-5 py-4 text-sm text-rose-800 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="flex items-start gap-2.5">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <div>
                  <p className="font-semibold text-rose-900">
                    Unable to load {itemLabel.toLowerCase()}
                  </p>
                  <p className="mt-0.5 leading-relaxed">{error.message}</p>
                </div>
              </div>

              {onRefresh ? (
                <button
                  type="button"
                  onClick={onRefresh}
                  className="inline-flex h-9 shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 text-sm font-medium text-rose-700 transition hover:bg-rose-100"
                >
                  <RefreshCw className="h-4 w-4" />
                  <span>Retry</span>
                </button>
              ) : null}
            </div>
          </div>
        ) : items.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
            <p className="text-sm font-semibold text-slate-800">{emptyTitle}</p>
            <p className="max-w-md text-sm text-slate-500">
              {hasActiveFilters
                ? 'No matching records found for the current search or filter criteria.'
                : emptyDescription}
            </p>
            <div className="mt-2 flex flex-wrap items-center justify-center gap-2">
              {hasActiveFilters && onClearFilters ? (
                <button
                  type="button"
                  onClick={onClearFilters}
                  className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-3.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
                >
                  Clear Filters
                </button>
              ) : null}
              {!hasActiveFilters && onAdd ? (
                <button
                  type="button"
                  onClick={onAdd}
                  className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-3.5 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700"
                >
                  <Plus className="h-4 w-4" />
                  <span>{addLabel}</span>
                </button>
              ) : null}
            </div>
          </div>
        ) : (
          <div className="relative overflow-x-auto">
            {loading ? (
              <div className="flex items-center gap-2 border-b border-blue-100 bg-blue-50/70 px-5 py-2 text-xs font-medium text-blue-700">
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Refreshing {itemLabel.toLowerCase()}...</span>
              </div>
            ) : null}
            {children}
          </div>
        )}
      </section>

      {pagination && pagination.totalCount > 0 ? (
        <MasterPagination
          page={pagination.page}
          totalPages={pagination.totalPages}
          totalCount={pagination.totalCount}
          hasPrevious={pagination.hasPrevious}
          hasNext={pagination.hasNext}
          loading={loading}
          itemLabel={itemLabel}
          onPageChange={onPageChange}
        />
      ) : null}
    </div>
  );
}

export default MasterListSection;
