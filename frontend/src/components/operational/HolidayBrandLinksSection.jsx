import { useCallback, useState } from 'react';
import { Link2, Loader2 } from 'lucide-react';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listBrands } from '../../services/masterDataService';
import {
  buildChangedOperationalPayload,
  createHolidayCalendarBrand,
  deleteHolidayCalendarBrand,
  listHolidayCalendarBrands,
  listHolidayCalendars,
  updateHolidayCalendarBrand,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';
import HolidayCalendarSelect from './HolidayCalendarSelect';

const PAGE_SIZE = 15;

function BrandCalendarLinkFormModal({
  mode,
  record,
  calendars,
  calendarsLoading,
  calendarsError,
  onCalendarCreated,
  onOpenCalendars,
  brands,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    calendar_id: record?.calendar_id ? String(record.calendar_id) : '',
    brand_id: record?.brand_id ? String(record.brand_id) : '',
    effective_from: record?.effective_from || '',
    effective_to: record?.effective_to || '',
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
    const brandIdNum = Number(formValues.brand_id);

    if (!Number.isInteger(calIdNum) || calIdNum <= 0) {
      setValidationError('Please select a holiday calendar.');
      return;
    }
    if (!Number.isInteger(brandIdNum) || brandIdNum <= 0) {
      setValidationError('Please select a brand.');
      return;
    }
    if (!formValues.effective_from) {
      setValidationError('Effective start date is required.');
      return;
    }
    if (
      formValues.effective_to &&
      formValues.effective_to < formValues.effective_from
    ) {
      setValidationError(
        'Effective end date cannot be earlier than effective start date.'
      );
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'holidayCalendarBrand',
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

  const selectableBrands = brands.filter(
    (b) =>
      String(b.status).toLowerCase() === 'active' ||
      String(b.brand_id) === formValues.brand_id
  );

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Brand Calendar Assignment' : 'Assign Calendar to Brand'}
      subtitle="Link an active holiday calendar to a brand over an effective date window"
      icon={Link2}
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
            form="hcb-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Assign Calendar'}</span>
          </button>
        </>
      }
    >
      <form id="hcb-form" onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="hcb-brand"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Brand <span className="text-rose-600">*</span>
            </label>
            <select
              id="hcb-brand"
              required
              value={formValues.brand_id}
              onChange={(e) => handleFieldChange('brand_id', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">Select Brand...</option>
              {selectableBrands.map((b) => (
                <option key={b.brand_id} value={String(b.brand_id)}>
                  {b.brand_name} ({b.brand_code})
                </option>
              ))}
            </select>
          </div>

          <HolidayCalendarSelect
            id="hcb-calendar"
            value={formValues.calendar_id}
            onChange={(nextCalendarId) =>
              handleFieldChange('calendar_id', nextCalendarId)
            }
            calendars={calendars}
            loading={calendarsLoading}
            error={calendarsError}
            disabled={busy}
            onlyActive
            onCalendarCreated={onCalendarCreated}
            onOpenCalendars={onOpenCalendars}
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="hcb-from"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective From <span className="text-rose-600">*</span>
            </label>
            <input
              id="hcb-from"
              type="date"
              required
              value={formValues.effective_from}
              onChange={(e) => handleFieldChange('effective_from', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="hcb-to"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective To
            </label>
            <input
              id="hcb-to"
              type="date"
              value={formValues.effective_to}
              onChange={(e) => handleFieldChange('effective_to', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>
      </form>
    </MasterModalShell>
  );
}

function HolidayBrandLinksSection({ onDataChanged, onOpenCalendars = null }) {
  const [calendarFilter, setCalendarFilter] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [activeOnFilter, setActiveOnFilter] = useState('');
  const [page, setPage] = useState(1);

  const linksQuery = useMasterListQuery(listHolidayCalendarBrands, {
    calendar_id: calendarFilter ? Number(calendarFilter) : undefined,
    brand_id: brandFilter ? Number(brandFilter) : undefined,
    active_on: activeOnFilter,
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
      return 'Brand Assignment';
    }
    return `${row.brand_name || row.brand_id} -> ${row.calendar_name || row.calendar_id}`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Brand Calendar Assignment',
    idField: 'id',
    getRecordTitle: getTitle,
    createFn: createHolidayCalendarBrand,
    updateFn: updateHolidayCalendarBrand,
    deleteFn: deleteHolidayCalendarBrand,
    onSuccessReload: () => {
      linksQuery.reload();
      onDataChanged?.();
    },
  });

  const hasActiveFilters = Boolean(
    calendarFilter || brandFilter || activeOnFilter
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
            <span className="font-semibold">+ New Calendar</span> inside Assign
            Calendar) before linking a brand.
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
        title="Brand Calendar Assignments"
        subtitle="Assign holiday calendars to brands over effective date windows used during roster checks."
        icon={Link2}
        addLabel="Assign Calendar"
        onAdd={actions.openCreate}
        onRefresh={() => {
          linksQuery.reload();
          calendarsQuery.reload();
          brandsQuery.reload();
        }}
        loading={linksQuery.loading}
        error={linksQuery.error}
        items={linksQuery.items}
        pagination={linksQuery.pagination}
        itemLabel="Brand Assignments"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={() => {
          setCalendarFilter('');
          setBrandFilter('');
          setActiveOnFilter('');
          setPage(1);
        }}
        onPageChange={setPage}
        emptyTitle="No brand calendar assignments found"
        emptyDescription="Link a holiday calendar to a brand so public holidays apply during roster checks."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <select
              aria-label="Filter links by brand"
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
              aria-label="Filter links by calendar"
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

            <input
              type="date"
              aria-label="Filter brand assignments active on date"
              title="Effective on date"
              value={activeOnFilter}
              onChange={(e) => {
                setActiveOnFilter(e.target.value);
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
              <th className="px-5 py-3">Brand</th>
              <th className="px-4 py-3">Holiday Calendar</th>
              <th className="px-4 py-3">Effective From</th>
              <th className="px-4 py-3">Effective To</th>
              <th className="px-4 py-3">Calendar Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {linksQuery.items.map((row) => (
              <tr key={row.id} className="transition hover:bg-slate-50/70">
                <td className="px-5 py-3.5">
                  <div className="font-medium text-slate-900">
                    {row.brand_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-slate-500">
                    {row.brand_code}
                  </div>
                </td>

                <td className="px-4 py-3.5 font-medium text-slate-800">
                  {row.calendar_name}
                </td>

                <td className="px-4 py-3.5 text-xs text-slate-600 tabular-nums">
                  {row.effective_from}
                </td>

                <td className="px-4 py-3.5 text-xs text-slate-600 tabular-nums">
                  {row.effective_to || (
                    <span className="text-slate-400">Ongoing</span>
                  )}
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={row.calendar_status} />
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
        <BrandCalendarLinkFormModal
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
          brands={brandsQuery.items}
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Brand Calendar Assignment"
          recordTitle={getTitle(actions.deleteTarget)}
          recordMeta={`Effective: ${actions.deleteTarget.effective_from} to ${actions.deleteTarget.effective_to || 'Ongoing'}`}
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

export default HolidayBrandLinksSection;
