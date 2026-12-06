import { useCallback, useState } from 'react';
import { Calendar, Loader2, Search } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  listBrands,
  MASTER_STATUS_OPTIONS,
} from '../../services/masterDataService';
import {
  buildChangedOperationalPayload,
  createHolidayCalendar,
  deleteHolidayCalendar,
  listHolidayCalendars,
  updateHolidayCalendar,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';

const PAGE_SIZE = 15;

function CalendarFormModal({
  mode,
  record,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    calendar_name: record?.calendar_name || '',
    description: record?.description || '',
    status: record?.status || 'Active',
  }));
  const [validationError, setValidationError] = useState(null);

  const handleFieldChange = (field, value) => {
    setValidationError(null);
    onClearError?.();
    setFormValues((prev) => ({ ...prev, [field]: value }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy) {
      return;
    }

    const name = formValues.calendar_name.trim();
    if (!name) {
      setValidationError('Calendar name is required.');
      return;
    }
    if (name.length > 100) {
      setValidationError('Calendar name must be at most 100 characters.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'holidayCalendar',
        record,
        formValues
      );
      if (changedCount === 0) {
        setValidationError('No changes detected to update.');
        return;
      }
      await onSubmit(payload);
    } else {
      await onSubmit(formValues);
    }
  };

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Holiday Calendar' : 'Add Holiday Calendar'}
      subtitle={
        isEdit
          ? `Update settings for ${record.calendar_name}`
          : 'Create a shared holiday calendar assignable to multiple brands'
      }
      icon={Calendar}
      busy={busy}
      errorMessage={validationError || errorMessage}
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="holiday-calendar-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Calendar'}</span>
          </button>
        </>
      }
    >
      <form
        id="holiday-calendar-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="cal-name"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Calendar Name <span className="text-rose-600">*</span>
            </label>
            <input
              id="cal-name"
              type="text"
              maxLength={100}
              required
              value={formValues.calendar_name}
              onChange={(e) => handleFieldChange('calendar_name', e.target.value)}
              placeholder="e.g. India National Holidays"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="cal-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="cal-status"
              value={formValues.status}
              onChange={(e) => handleFieldChange('status', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              {MASTER_STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label
            htmlFor="cal-desc"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Description
          </label>
          <textarea
            id="cal-desc"
            rows={3}
            value={formValues.description}
            onChange={(e) => handleFieldChange('description', e.target.value)}
            placeholder="Optional description..."
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function HolidayCalendarsSection({ onDataChanged }) {
  const [searchInput, setSearchInput] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const calendarsQuery = useMasterListQuery(listHolidayCalendars, {
    search: debouncedSearch,
    brand_id: brandFilter ? Number(brandFilter) : undefined,
    status: statusFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const brandsQuery = useMasterListQuery(listBrands, {
    page: 1,
    page_size: 200,
  });

  const getTitle = useCallback(
    (cal) => cal?.calendar_name || 'Holiday Calendar',
    []
  );

  const actions = useMasterEntityActions({
    entityLabel: 'Holiday Calendar',
    idField: 'calendar_id',
    getRecordTitle: getTitle,
    createFn: createHolidayCalendar,
    updateFn: updateHolidayCalendar,
    deleteFn: deleteHolidayCalendar,
    onSuccessReload: () => {
      calendarsQuery.reload();
      onDataChanged?.();
    },
  });

  const hasActiveFilters = Boolean(searchInput || brandFilter || statusFilter);

  return (
    <div className="space-y-4">
      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Holiday Calendars"
        subtitle="Manage reusable holiday calendars and review linked holiday counts and brands."
        icon={Calendar}
        addLabel="Add Calendar"
        onAdd={actions.openCreate}
        onRefresh={() => {
          calendarsQuery.reload();
          brandsQuery.reload();
        }}
        loading={calendarsQuery.loading}
        error={calendarsQuery.error}
        items={calendarsQuery.items}
        pagination={calendarsQuery.pagination}
        itemLabel="Holiday Calendars"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={() => {
          setSearchInput('');
          setBrandFilter('');
          setStatusFilter('');
          setPage(1);
        }}
        onPageChange={setPage}
        emptyTitle="No holiday calendars found"
        emptyDescription="Create a holiday calendar and attach holidays and brands to it."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search holiday calendars"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search calendar name..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter calendars by brand"
              value={brandFilter}
              onChange={(e) => {
                setBrandFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Brands</option>
              {brandsQuery.items.map((b) => (
                <option key={b.brand_id} value={String(b.brand_id)}>
                  {b.brand_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter calendars by status"
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Statuses</option>
              {MASTER_STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt}
                </option>
              ))}
            </select>
          </div>
        }
      >
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold tracking-wide text-slate-600 uppercase">
            <tr>
              <th className="px-5 py-3">Calendar</th>
              <th className="px-4 py-3">Assigned Brands</th>
              <th className="px-4 py-3 text-center">Holidays</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {calendarsQuery.items.map((cal) => (
              <tr
                key={cal.calendar_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">
                    {cal.calendar_name}
                  </div>
                  <div className="mt-0.5 line-clamp-1 text-xs text-slate-500">
                    {cal.description || '—'}
                  </div>
                </td>

                <td className="px-4 py-3.5">
                  {cal.assigned_brands && cal.assigned_brands.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {cal.assigned_brands.map((link) => (
                        <span
                          key={link.id}
                          className="inline-flex items-center rounded-md border border-sky-200 bg-sky-50 px-2 py-0.5 text-xs font-medium text-sky-700"
                        >
                          {link.brand_name}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <span className="text-xs text-slate-400">No brands linked</span>
                  )}
                </td>

                <td className="px-4 py-3.5 text-center">
                  <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-700 tabular-nums">
                    {cal.holiday_count}
                  </span>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={cal.status} />
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={cal.calendar_name}
                    status={cal.status}
                    statusBusy={actions.statusBusyId === cal.calendar_id}
                    onEdit={() => actions.openEdit(cal)}
                    onToggleStatus={() => actions.toggleStatus(cal)}
                    onDelete={() => actions.openDelete(cal)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <CalendarFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Holiday Calendar"
          recordTitle={getTitle(actions.deleteTarget)}
          recordMeta={`Holidays: ${actions.deleteTarget.holiday_count} • Brand Assignments: ${actions.deleteTarget.brand_assignment_count}`}
          status={actions.deleteTarget.status}
          busy={actions.deleteBusy}
          error={actions.deleteError}
          onConfirmDelete={actions.confirmDelete}
          onDeactivateInstead={actions.deactivateDeleteTarget}
          onClose={actions.closeDelete}
        />
      ) : null}
    </div>
  );
}

export default HolidayCalendarsSection;
