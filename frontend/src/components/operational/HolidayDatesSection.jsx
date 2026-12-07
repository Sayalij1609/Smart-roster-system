import { useCallback, useState } from 'react';
import { CalendarDays, Loader2, Search } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listBrands } from '../../services/masterDataService';
import {
  buildChangedOperationalPayload,
  createPublicHoliday,
  deletePublicHoliday,
  listHolidayCalendars,
  listPublicHolidays,
  updatePublicHoliday,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';
import HolidayCalendarSelect from './HolidayCalendarSelect';

const PAGE_SIZE = 15;

function HolidayFormModal({
  mode,
  record,
  calendars,
  calendarsLoading,
  calendarsError,
  onCalendarCreated,
  onOpenCalendars,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    calendar_id: record?.calendar_id ? String(record.calendar_id) : '',
    holiday_name: record?.holiday_name || '',
    holiday_date: record?.holiday_date || '',
    description: record?.description || '',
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

    const calIdNum = Number(formValues.calendar_id);
    const name = formValues.holiday_name.trim();

    if (!Number.isInteger(calIdNum) || calIdNum <= 0) {
      setValidationError('Please select a holiday calendar.');
      return;
    }
    if (!name) {
      setValidationError('Holiday name is required.');
      return;
    }
    if (name.length > 100) {
      setValidationError('Holiday name must be at most 100 characters.');
      return;
    }
    if (!formValues.holiday_date) {
      setValidationError('Holiday date is required.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'publicHoliday',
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
      title={isEdit ? 'Edit Public Holiday' : 'Add Public Holiday'}
      subtitle={
        isEdit
          ? `Update details for ${record.holiday_name}`
          : 'Add a public holiday date to a holiday calendar'
      }
      icon={CalendarDays}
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
            form="public-holiday-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Holiday'}</span>
          </button>
        </>
      }
    >
      <form
        id="public-holiday-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <HolidayCalendarSelect
          id="ph-calendar"
          value={formValues.calendar_id}
          onChange={(nextCalendarId) =>
            handleFieldChange('calendar_id', nextCalendarId)
          }
          calendars={calendars}
          loading={calendarsLoading}
          error={calendarsError}
          disabled={busy}
          onCalendarCreated={onCalendarCreated}
          onOpenCalendars={onOpenCalendars}
        />

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="ph-name"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Holiday Name <span className="text-rose-600">*</span>
            </label>
            <input
              id="ph-name"
              type="text"
              maxLength={100}
              required
              value={formValues.holiday_name}
              onChange={(e) => handleFieldChange('holiday_name', e.target.value)}
              placeholder="e.g. Republic Day"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="ph-date"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Holiday Date <span className="text-rose-600">*</span>
            </label>
            <input
              id="ph-date"
              type="date"
              required
              value={formValues.holiday_date}
              onChange={(e) => handleFieldChange('holiday_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="ph-desc"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Description
          </label>
          <textarea
            id="ph-desc"
            rows={3}
            value={formValues.description}
            onChange={(e) => handleFieldChange('description', e.target.value)}
            placeholder="Optional notes..."
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function HolidayDatesSection({ onOpenCalendars = null }) {
  const [searchInput, setSearchInput] = useState('');
  const [calendarFilter, setCalendarFilter] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [startDateFilter, setStartDateFilter] = useState('');
  const [endDateFilter, setEndDateFilter] = useState('');
  const [page, setPage] = useState(1);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const holidaysQuery = useMasterListQuery(listPublicHolidays, {
    search: debouncedSearch,
    calendar_id: calendarFilter ? Number(calendarFilter) : undefined,
    brand_id: brandFilter ? Number(brandFilter) : undefined,
    start_date: startDateFilter,
    end_date: endDateFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const calendarsQuery = useMasterListQuery(listHolidayCalendars, {
    page: 1,
    page_size: 200,
  });
  const brandsQuery = useMasterListQuery(listBrands, {
    page: 1,
    page_size: 200,
  });

  const getTitle = useCallback((row) => {
    if (!row) {
      return 'Public Holiday';
    }
    return `${row.holiday_name} (${row.holiday_date})`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Public Holiday',
    idField: 'holiday_id',
    getRecordTitle: getTitle,
    createFn: createPublicHoliday,
    updateFn: updatePublicHoliday,
    deleteFn: deletePublicHoliday,
    onSuccessReload: () => {
      holidaysQuery.reload();
      calendarsQuery.reload();
    },
  });

  const hasActiveFilters = Boolean(
    searchInput ||
      calendarFilter ||
      brandFilter ||
      startDateFilter ||
      endDateFilter
  );

  return (
    <div className="space-y-4">
      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      {!calendarsQuery.loading &&
      !calendarsQuery.error &&
      calendarsQuery.items.length === 0 ? (
        <div className="flex flex-col gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <span className="font-semibold">No Holiday Calendars yet:</span>{' '}
            create a calendar first (or click{' '}
            <span className="font-semibold">+ New Calendar</span> inside the Add
            Holiday modal) before adding holiday dates.
          </div>
          {onOpenCalendars ? (
            <button
              type="button"
              onClick={onOpenCalendars}
              className="shrink-0 rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100"
            >
              Go to Holiday Calendars
            </button>
          ) : null}
        </div>
      ) : null}

      <MasterListSection
        title="Public Holidays"
        subtitle="View and maintain holiday dates per calendar along with currently linked brands."
        icon={CalendarDays}
        addLabel="Add Holiday"
        onAdd={actions.openCreate}
        onRefresh={() => {
          holidaysQuery.reload();
          calendarsQuery.reload();
          brandsQuery.reload();
        }}
        loading={holidaysQuery.loading}
        error={holidaysQuery.error}
        items={holidaysQuery.items}
        pagination={holidaysQuery.pagination}
        itemLabel="Public Holidays"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={() => {
          setSearchInput('');
          setCalendarFilter('');
          setBrandFilter('');
          setStartDateFilter('');
          setEndDateFilter('');
          setPage(1);
        }}
        onPageChange={setPage}
        emptyTitle="No public holidays found"
        emptyDescription="Add a holiday date to an active holiday calendar."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search public holidays"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search holiday or calendar..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter holidays by calendar"
              value={calendarFilter}
              onChange={(e) => {
                setCalendarFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Calendars</option>
              {calendarsQuery.items.map((c) => (
                <option key={c.calendar_id} value={String(c.calendar_id)}>
                  {c.calendar_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter holidays by brand"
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

            <input
              type="date"
              aria-label="Holiday filter from date"
              title="From date"
              value={startDateFilter}
              onChange={(e) => {
                setStartDateFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />

            <input
              type="date"
              aria-label="Holiday filter to date"
              title="To date"
              value={endDateFilter}
              onChange={(e) => {
                setEndDateFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        }
      >
        <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
          <thead className="bg-slate-50 text-xs font-semibold tracking-wide text-slate-600 uppercase">
            <tr>
              <th className="px-5 py-3">Holiday</th>
              <th className="px-4 py-3">Date</th>
              <th className="px-4 py-3">Calendar</th>
              <th className="px-4 py-3">Assigned Brands</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {holidaysQuery.items.map((row) => (
              <tr
                key={row.holiday_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-medium text-slate-900">
                    {row.holiday_name}
                  </div>
                  <div className="mt-0.5 line-clamp-1 text-xs text-slate-500">
                    {row.description || '—'}
                  </div>
                </td>

                <td className="px-4 py-3.5 text-xs font-medium text-slate-700 tabular-nums">
                  {row.holiday_date}
                </td>

                <td className="px-4 py-3.5">
                  <div className="font-medium text-slate-800">
                    {row.calendar_name}
                  </div>
                  <div className="mt-1">
                    <MasterStatusBadge status={row.calendar_status} />
                  </div>
                </td>

                <td className="px-4 py-3.5">
                  {row.assigned_brands && row.assigned_brands.length > 0 ? (
                    <div className="flex flex-wrap gap-1.5">
                      {row.assigned_brands.map((link) => (
                        <span
                          key={link.id}
                          className="inline-flex items-center rounded-md border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700"
                        >
                          {link.brand_name}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <span className="text-xs text-slate-400">
                      Not linked to brands
                    </span>
                  )}
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={getTitle(row)}
                    status={row.calendar_status}
                    onEdit={() => actions.openEdit(row)}
                    onDelete={() => actions.openDelete(row)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <HolidayFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
          calendars={calendarsQuery.items}
          calendarsLoading={calendarsQuery.loading}
          calendarsError={calendarsQuery.error}
          onCalendarCreated={() => calendarsQuery.reload()}
          onOpenCalendars={
            onOpenCalendars
              ? () => {
                  actions.closeFormModal();
                  onOpenCalendars();
                }
              : null
          }
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Public Holiday"
          recordTitle={getTitle(actions.deleteTarget)}
          recordMeta={`Calendar: ${actions.deleteTarget.calendar_name || actions.deleteTarget.calendar_id}`}
          status={actions.deleteTarget.calendar_status}
          busy={actions.deleteBusy}
          error={actions.deleteError}
          onConfirmDelete={actions.confirmDelete}
          onClose={actions.closeDelete}
        />
      ) : null}
    </div>
  );
}

export default HolidayDatesSection;
