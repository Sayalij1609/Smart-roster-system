import { useCallback, useState } from 'react';
import { GitBranch, Loader2, Search } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  buildChangedMasterPayload,
  createProcess,
  deleteProcess,
  listBrands,
  listProcesses,
  MASTER_STATUS_OPTIONS,
  updateProcess,
} from '../../services/masterDataService';
import MasterConfirmDeleteDialog from './MasterConfirmDeleteDialog';
import MasterFeedbackBanner from './MasterFeedbackBanner';
import MasterListSection from './MasterListSection';
import MasterModalShell from './MasterModalShell';
import MasterRowActions from './MasterRowActions';
import MasterStatusBadge from './MasterStatusBadge';

const PAGE_SIZE = 15;

function ProcessFormModal({
  mode,
  record,
  brands,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    brand_id: record?.brand_id ? String(record.brand_id) : '',
    process_code: record?.process_code || '',
    process_name: record?.process_name || '',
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

    const brandIdNum = Number(formValues.brand_id);
    const code = formValues.process_code.trim();
    const name = formValues.process_name.trim();

    if (!Number.isInteger(brandIdNum) || brandIdNum <= 0) {
      setValidationError('Please select a parent brand.');
      return;
    }
    if (!code) {
      setValidationError('Process code is required.');
      return;
    }
    if (code.length > 20) {
      setValidationError('Process code must be at most 20 characters.');
      return;
    }
    if (!name) {
      setValidationError('Process name is required.');
      return;
    }
    if (name.length > 100) {
      setValidationError('Process name must be at most 100 characters.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedMasterPayload(
        'process',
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
    (brand) =>
      String(brand.status).toLowerCase() === 'active' ||
      String(brand.brand_id) === formValues.brand_id
  );

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Process' : 'Add Process'}
      subtitle={
        isEdit
          ? `Update process definition for ${record.process_name}`
          : 'Create a service process linked to a client brand'
      }
      icon={GitBranch}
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
            form="process-master-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Process'}</span>
          </button>
        </>
      }
    >
      <form
        id="process-master-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="process-brand"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Brand <span className="text-rose-600">*</span>
            </label>
            <select
              id="process-brand"
              required
              value={formValues.brand_id}
              onChange={(e) => handleFieldChange('brand_id', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">Select Brand...</option>
              {selectableBrands.map((brand) => (
                <option key={brand.brand_id} value={String(brand.brand_id)}>
                  {brand.brand_name} ({brand.brand_code})
                  {String(brand.status).toLowerCase() !== 'active'
                    ? ` [${brand.status}]`
                    : ''}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="process-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="process-status"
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

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="process-code"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Process Code <span className="text-rose-600">*</span>
            </label>
            <input
              id="process-code"
              type="text"
              maxLength={20}
              required
              value={formValues.process_code}
              onChange={(e) =>
                handleFieldChange('process_code', e.target.value)
              }
              placeholder="e.g. VOICE_IN"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="process-name"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Process Name <span className="text-rose-600">*</span>
            </label>
            <input
              id="process-name"
              type="text"
              maxLength={100}
              required
              value={formValues.process_name}
              onChange={(e) =>
                handleFieldChange('process_name', e.target.value)
              }
              placeholder="e.g. Inbound Voice"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div>
          <label
            htmlFor="process-description"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Description
          </label>
          <textarea
            id="process-description"
            rows={3}
            value={formValues.description}
            onChange={(e) => handleFieldChange('description', e.target.value)}
            placeholder="Optional scope notes for this process..."
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>
      </form>
    </MasterModalShell>
  );
}

function ProcessesTab() {
  const [searchInput, setSearchInput] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const processesQuery = useMasterListQuery(listProcesses, {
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

  const getProcessTitle = useCallback(
    (proc) =>
      proc ? `${proc.process_name} (${proc.process_code})` : 'Process',
    []
  );

  const actions = useMasterEntityActions({
    entityLabel: 'Process',
    idField: 'process_id',
    getRecordTitle: getProcessTitle,
    createFn: createProcess,
    updateFn: updateProcess,
    deleteFn: deleteProcess,
    onSuccessReload: () => {
      processesQuery.reload();
      brandsQuery.reload();
    },
  });

  const hasActiveFilters = Boolean(searchInput || brandFilter || statusFilter);

  const handleClearFilters = () => {
    setSearchInput('');
    setBrandFilter('');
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
        title="Processes"
        subtitle="Manage client processes and queues associated with each brand."
        icon={GitBranch}
        addLabel="Add Process"
        onAdd={actions.openCreate}
        onRefresh={() => {
          processesQuery.reload();
          brandsQuery.reload();
        }}
        loading={processesQuery.loading}
        error={processesQuery.error}
        items={processesQuery.items}
        pagination={processesQuery.pagination}
        itemLabel="Processes"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No processes found"
        emptyDescription="Add a process under a brand to configure staffing assignments."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search processes"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search by process code, name, or brand..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter processes by brand"
              value={brandFilter}
              onChange={(e) => {
                setBrandFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Brands</option>
              {brandsQuery.items.map((brand) => (
                <option key={brand.brand_id} value={String(brand.brand_id)}>
                  {brand.brand_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter processes by status"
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
              <th className="px-5 py-3">Process</th>
              <th className="px-4 py-3">Brand</th>
              <th className="px-4 py-3">Description</th>
              <th className="px-4 py-3 text-center">Assignments</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {processesQuery.items.map((proc) => (
              <tr
                key={proc.process_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">
                    {proc.process_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-blue-600">
                    {proc.process_code}
                  </div>
                </td>

                <td className="px-4 py-3.5">
                  <div className="font-medium text-slate-800">
                    {proc.brand_name}
                  </div>
                  <div className="font-mono text-xs text-slate-400">
                    {proc.brand_code}
                  </div>
                </td>

                <td className="max-w-sm px-4 py-3.5 text-slate-600">
                  <p className="line-clamp-2">{proc.description || '—'}</p>
                </td>

                <td className="px-4 py-3.5 text-center">
                  <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-700 tabular-nums">
                    {proc.assignment_count}
                  </span>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={proc.status} />
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={proc.process_name}
                    status={proc.status}
                    statusBusy={actions.statusBusyId === proc.process_id}
                    onEdit={() => actions.openEdit(proc)}
                    onToggleStatus={() => actions.toggleStatus(proc)}
                    onDelete={() => actions.openDelete(proc)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <ProcessFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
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
          entityLabel="Process"
          recordTitle={getProcessTitle(actions.deleteTarget)}
          recordMeta={`Brand: ${actions.deleteTarget.brand_name || actions.deleteTarget.brand_id} • Assignments: ${actions.deleteTarget.assignment_count}`}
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

export default ProcessesTab;
