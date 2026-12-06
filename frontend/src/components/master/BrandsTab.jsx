import { useCallback, useState } from 'react';
import { Building2, Loader2, Search } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  buildChangedMasterPayload,
  createBrand,
  deleteBrand,
  listBrands,
  MASTER_STATUS_OPTIONS,
  updateBrand,
} from '../../services/masterDataService';
import MasterConfirmDeleteDialog from './MasterConfirmDeleteDialog';
import MasterFeedbackBanner from './MasterFeedbackBanner';
import MasterListSection from './MasterListSection';
import MasterModalShell from './MasterModalShell';
import MasterRowActions from './MasterRowActions';
import MasterStatusBadge from './MasterStatusBadge';

const PAGE_SIZE = 15;

function BrandFormModal({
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
    brand_code: record?.brand_code || '',
    brand_name: record?.brand_name || '',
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

    const code = formValues.brand_code.trim();
    const name = formValues.brand_name.trim();

    if (!code) {
      setValidationError('Brand code is required.');
      return;
    }
    if (code.length > 20) {
      setValidationError('Brand code must be at most 20 characters.');
      return;
    }
    if (!name) {
      setValidationError('Brand name is required.');
      return;
    }
    if (name.length > 100) {
      setValidationError('Brand name must be at most 100 characters.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedMasterPayload(
        'brand',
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
      title={isEdit ? 'Edit Brand' : 'Add Brand'}
      subtitle={
        isEdit
          ? `Update metadata for ${record.brand_name}`
          : 'Create a client brand for organizing operational processes'
      }
      icon={Building2}
      busy={busy}
      errorMessage={validationError || errorMessage}
      onClose={onClose}
      footer={
        <>
          <button
            type="button"
            onClick={onClose}
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            form="brand-master-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Brand'}</span>
          </button>
        </>
      }
    >
      <form id="brand-master-form" onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="brand-code"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Brand Code <span className="text-rose-600">*</span>
            </label>
            <input
              id="brand-code"
              type="text"
              maxLength={20}
              required
              value={formValues.brand_code}
              onChange={(e) => handleFieldChange('brand_code', e.target.value)}
              placeholder="e.g. BRD04"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="brand-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="brand-status"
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
            htmlFor="brand-name"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Brand Name <span className="text-rose-600">*</span>
          </label>
          <input
            id="brand-name"
            type="text"
            maxLength={100}
            required
            value={formValues.brand_name}
            onChange={(e) => handleFieldChange('brand_name', e.target.value)}
            placeholder="e.g. Northwind Support"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>

        <div>
          <label
            htmlFor="brand-description"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Description
          </label>
          <textarea
            id="brand-description"
            rows={3}
            value={formValues.description}
            onChange={(e) => handleFieldChange('description', e.target.value)}
            placeholder="Optional summary of supported brand operations..."
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function BrandsTab() {
  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const brandsQuery = useMasterListQuery(listBrands, {
    search: debouncedSearch,
    status: statusFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const getBrandTitle = useCallback(
    (brand) => (brand ? `${brand.brand_name} (${brand.brand_code})` : 'Brand'),
    []
  );

  const actions = useMasterEntityActions({
    entityLabel: 'Brand',
    idField: 'brand_id',
    getRecordTitle: getBrandTitle,
    createFn: createBrand,
    updateFn: updateBrand,
    deleteFn: deleteBrand,
    onSuccessReload: () => {
      brandsQuery.reload();
    },
  });

  const hasActiveFilters = Boolean(searchInput || statusFilter);

  const handleClearFilters = () => {
    setSearchInput('');
    setStatusFilter('');
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Brands"
        subtitle="Manage client brands linked to operational processes and employee assignments."
        icon={Building2}
        addLabel="Add Brand"
        onAdd={actions.openCreate}
        onRefresh={brandsQuery.reload}
        loading={brandsQuery.loading}
        error={brandsQuery.error}
        items={brandsQuery.items}
        pagination={brandsQuery.pagination}
        itemLabel="Brands"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No brands found"
        emptyDescription="Add a brand to organize processes and staff assignments."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search brands"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search by brand code or name..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter brands by status"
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
              <th className="px-5 py-3">Brand</th>
              <th className="px-4 py-3">Description</th>
              <th className="px-4 py-3 text-center">Processes</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {brandsQuery.items.map((brand) => (
              <tr
                key={brand.brand_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">
                    {brand.brand_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-blue-600">
                    {brand.brand_code}
                  </div>
                </td>

                <td className="max-w-md px-4 py-3.5 text-slate-600">
                  <p className="line-clamp-2">{brand.description || '—'}</p>
                </td>

                <td className="px-4 py-3.5 text-center">
                  <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-700 tabular-nums">
                    {brand.process_count}
                  </span>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={brand.status} />
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={brand.brand_name}
                    status={brand.status}
                    statusBusy={actions.statusBusyId === brand.brand_id}
                    onEdit={() => actions.openEdit(brand)}
                    onToggleStatus={() => actions.toggleStatus(brand)}
                    onDelete={() => actions.openDelete(brand)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <BrandFormModal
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
          entityLabel="Brand"
          recordTitle={getBrandTitle(actions.deleteTarget)}
          recordMeta={`Linked Processes: ${actions.deleteTarget.process_count}`}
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

export default BrandsTab;
