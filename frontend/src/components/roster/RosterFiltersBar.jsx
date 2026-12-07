import { Filter, RotateCcw } from 'lucide-react';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  listBrands,
  listEmployees,
  listProcesses,
} from '../../services/masterDataService';

const SCHEDULE_STATUS_OPTIONS = [
  'Working',
  'Weekly Off',
  'Leave',
  'Comp-Off',
  'Public Holiday Off',
];

const PAGE_SIZE_OPTIONS = [25, 50, 100, 200];

function RosterFiltersBar({
  filters,
  validationError,
  disabled,
  loading,
  hasActiveFilters,
  onFilterChange,
  onPageSizeChange,
  onApplyFilters,
  onClearFilters,
}) {
  const employeesQuery = useMasterListQuery(listEmployees, {
    page: 1,
    page_size: 200,
  });
  const brandsQuery = useMasterListQuery(listBrands, {
    page: 1,
    page_size: 200,
  });
  const processesQuery = useMasterListQuery(listProcesses, {
    page: 1,
    page_size: 200,
  });

  const filteredProcesses = processesQuery.items.filter((proc) =>
    filters.brand_id ? String(proc.brand_id) === String(filters.brand_id) : true
  );

  const handleSubmit = (event) => {
    event.preventDefault();
    onApplyFilters();
  };

  return (
    <section className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-xs sm:p-6">
      <div className="flex flex-col gap-1 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-center gap-2">
          <Filter className="h-4 w-4 text-blue-600" />
          <h3 className="text-sm font-bold text-slate-900">
            Entry Filters
          </h3>
        </div>
        <p className="text-xs text-slate-500">
          Use either Exact Date or a Start/End Date range (mutually exclusive).
          Filter IDs must be positive integers.
        </p>
      </div>

      <form onSubmit={handleSubmit} className="mt-4 space-y-4" noValidate>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-roster-date"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Exact Date
            </label>
            <input
              id="filter-roster-date"
              type="date"
              value={filters.roster_date}
              onChange={(event) =>
                onFilterChange('roster_date', event.target.value)
              }
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-start-date"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Start Date
            </label>
            <input
              id="filter-start-date"
              type="date"
              value={filters.start_date}
              onChange={(event) =>
                onFilterChange('start_date', event.target.value)
              }
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-end-date"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              End Date
            </label>
            <input
              id="filter-end-date"
              type="date"
              value={filters.end_date}
              onChange={(event) =>
                onFilterChange('end_date', event.target.value)
              }
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            />
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-schedule-status"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Schedule Status
            </label>
            <select
              id="filter-schedule-status"
              value={filters.schedule_status}
              onChange={(event) =>
                onFilterChange('schedule_status', event.target.value)
              }
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              <option value="">All Statuses</option>
              {SCHEDULE_STATUS_OPTIONS.map((status) => (
                <option key={status} value={status}>
                  {status}
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-employee-id"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Employee
            </label>
            <select
              id="filter-employee-id"
              value={filters.employee_id}
              onChange={(event) =>
                onFilterChange('employee_id', event.target.value)
              }
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              <option value="">All Employees</option>
              {employeesQuery.items.map((emp) => (
                <option key={emp.employee_id} value={String(emp.employee_id)}>
                  {emp.full_name} ({emp.employee_code})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-process-id"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Process
            </label>
            <select
              id="filter-process-id"
              value={filters.process_id}
              onChange={(event) =>
                onFilterChange('process_id', event.target.value)
              }
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              <option value="">All Processes</option>
              {filteredProcesses.map((proc) => (
                <option key={proc.process_id} value={String(proc.process_id)}>
                  {proc.process_name} ({proc.process_code})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-brand-id"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Brand
            </label>
            <select
              id="filter-brand-id"
              value={filters.brand_id}
              onChange={(event) => {
                onFilterChange('brand_id', event.target.value);
                if (event.target.value && filters.process_id) {
                  const selProc = processesQuery.items.find(
                    (p) => String(p.process_id) === String(filters.process_id)
                  );
                  if (selProc && String(selProc.brand_id) !== event.target.value) {
                    onFilterChange('process_id', '');
                  }
                }
              }}
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              <option value="">All Brands</option>
              {brandsQuery.items.map((brand) => (
                <option key={brand.brand_id} value={String(brand.brand_id)}>
                  {brand.brand_name} ({brand.brand_code})
                </option>
              ))}
            </select>
          </div>

          <div className="flex flex-col gap-1.5">
            <label
              htmlFor="filter-page-size"
              className="text-xs font-semibold uppercase tracking-wide text-slate-500"
            >
              Page Size
            </label>
            <select
              id="filter-page-size"
              value={filters.page_size}
              onChange={(event) => onPageSizeChange(event.target.value)}
              disabled={disabled || loading}
              className="h-10 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-800 tabular-nums outline-none transition focus:border-blue-600 focus:ring-2 focus:ring-blue-100 disabled:cursor-not-allowed disabled:bg-slate-50"
            >
              {PAGE_SIZE_OPTIONS.map((size) => (
                <option key={size} value={String(size)}>
                  {size} per page
                </option>
              ))}
            </select>
          </div>
        </div>

        {validationError && (
          <div
            role="alert"
            className="rounded-lg border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
          >
            {validationError}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-slate-100 pt-3">
          <button
            type="button"
            onClick={onClearFilters}
            disabled={disabled || loading || !hasActiveFilters}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3.5 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            <span>Clear Filters</span>
          </button>

          <button
            type="submit"
            disabled={disabled || loading}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Filter className="h-3.5 w-3.5" />
            <span>Apply Filters</span>
          </button>
        </div>
      </form>
    </section>
  );
}

export default RosterFiltersBar;
