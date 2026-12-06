import { useCallback, useEffect, useState } from 'react';
import { AlertCircle, Info, Layers, Loader2, Search, Users } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  buildChangedMasterPayload,
  createPod,
  deletePod,
  getPod,
  listPods,
  MASTER_STATUS_OPTIONS,
  parseMasterApiError,
  updatePod,
} from '../../services/masterDataService';
import MasterConfirmDeleteDialog from './MasterConfirmDeleteDialog';
import MasterFeedbackBanner from './MasterFeedbackBanner';
import MasterListSection from './MasterListSection';
import MasterModalShell from './MasterModalShell';
import MasterRowActions from './MasterRowActions';
import MasterStatusBadge from './MasterStatusBadge';

const PAGE_SIZE = 15;

function PodDetailModal({ pod, onClose }) {
  const podId = pod?.pod_id;
  const [state, setState] = useState({
    loadedId: null,
    detail: null,
    error: null,
  });

  useEffect(() => {
    if (!podId) {
      return undefined;
    }

    let ignore = false;
    const controller = new AbortController();

    getPod(podId, { signal: controller.signal })
      .then((detailData) => {
        if (ignore) {
          return;
        }
        setState({ loadedId: podId, detail: detailData, error: null });
      })
      .catch((err) => {
        if (ignore) {
          return;
        }
        const parsed = parseMasterApiError(err);
        if (parsed.isCanceled) {
          return;
        }
        setState({ loadedId: podId, detail: null, error: parsed.message });
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [podId]);

  const loading = Boolean(podId) && state.loadedId !== podId;
  const record = (!loading && state.detail) || pod;
  const members = !loading && state.detail?.members ? state.detail.members : [];
  const error = !loading ? state.error : null;

  return (
    <MasterModalShell
      title={record?.pod_name || 'Pod Details'}
      subtitle="Team grouping and currently assigned employees"
      icon={Layers}
      maxWidthClass="max-w-xl"
      onClose={onClose}
      footer={
        <button
          type="button"
          onClick={onClose}
          className="inline-flex h-9 cursor-pointer items-center rounded-lg border border-slate-200 bg-white px-4 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
        >
          Close
        </button>
      }
    >
      <div className="space-y-4">
        <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Status
            </p>
            <div className="mt-1">
              <MasterStatusBadge status={record?.status} />
            </div>
          </div>

          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Assigned Members
            </p>
            <p className="mt-1 text-sm font-semibold text-slate-900 tabular-nums">
              {record?.member_count ?? 0}
            </p>
          </div>

          <div className="sm:col-span-2">
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Description
            </p>
            <p className="mt-1 text-sm text-slate-700">
              {record?.description || 'No description provided.'}
            </p>
          </div>
        </div>

        <div className="flex items-start gap-2 rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs text-slate-600">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-500" />
          <span>
            Pod membership is stored on each employee record (`employees.pod_id`).
            The current database schema does not store a separate pod lead column.
          </span>
        </div>

        <section>
          <div className="mb-2 flex items-center gap-2">
            <Users className="h-4 w-4 text-blue-600" />
            <h3 className="text-sm font-bold text-slate-900">
              Pod Members
            </h3>
          </div>

          {loading ? (
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 px-4 py-6 text-sm text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
              <span>Loading pod members...</span>
            </div>
          ) : error ? (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          ) : members.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 px-4 py-6 text-center text-sm text-slate-500">
              No employees are currently assigned to this pod.
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-3.5 py-2.5 font-semibold">Code</th>
                    <th className="px-3.5 py-2.5 font-semibold">Employee Name</th>
                    <th className="px-3.5 py-2.5 font-semibold">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white text-slate-700">
                  {members.map((member) => (
                    <tr key={member.employee_id}>
                      <td className="px-3.5 py-2.5 font-mono text-slate-500">
                        {member.employee_code}
                      </td>
                      <td className="px-3.5 py-2.5 font-medium text-slate-900">
                        {member.full_name}
                      </td>
                      <td className="px-3.5 py-2.5">
                        <MasterStatusBadge status={member.status} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </MasterModalShell>
  );
}

function PodFormModal({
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
    pod_name: record?.pod_name || '',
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

    const name = formValues.pod_name.trim();
    if (!name) {
      setValidationError('Pod name is required.');
      return;
    }
    if (name.length > 100) {
      setValidationError('Pod name must be at most 100 characters.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedMasterPayload(
        'pod',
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
      title={isEdit ? 'Edit Pod' : 'Add Pod'}
      subtitle={
        isEdit
          ? `Update details for ${record.pod_name}`
          : 'Create a team pod for grouping workforce members'
      }
      icon={Layers}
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
            form="pod-master-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Pod'}</span>
          </button>
        </>
      }
    >
      <form id="pod-master-form" onSubmit={handleSubmit} className="space-y-4">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="pod-name"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Pod Name <span className="text-rose-600">*</span>
            </label>
            <input
              id="pod-name"
              type="text"
              maxLength={100}
              required
              value={formValues.pod_name}
              onChange={(e) => handleFieldChange('pod_name', e.target.value)}
              placeholder="e.g. Pod Delta"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="pod-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="pod-status"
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
            htmlFor="pod-description"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Description
          </label>
          <textarea
            id="pod-description"
            rows={3}
            value={formValues.description}
            onChange={(e) => handleFieldChange('description', e.target.value)}
            placeholder="Optional description of pod scope or shift focus..."
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>

        <p className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          Assign employees to this pod from the Employees directory. The
          existing `pods` schema does not include a pod lead column.
        </p>
      </form>
    </MasterModalShell>
  );
}

function PodsTab() {
  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);
  const [detailPod, setDetailPod] = useState(null);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const podsQuery = useMasterListQuery(listPods, {
    search: debouncedSearch,
    status: statusFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const getPodTitle = useCallback((pod) => pod?.pod_name || 'Pod', []);

  const actions = useMasterEntityActions({
    entityLabel: 'Pod',
    idField: 'pod_id',
    getRecordTitle: getPodTitle,
    createFn: createPod,
    updateFn: updatePod,
    deleteFn: deletePod,
    onSuccessReload: () => {
      podsQuery.reload();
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
        title="Pods"
        subtitle="Manage team pods and review employee membership counts."
        icon={Layers}
        addLabel="Add Pod"
        onAdd={actions.openCreate}
        onRefresh={podsQuery.reload}
        loading={podsQuery.loading}
        error={podsQuery.error}
        items={podsQuery.items}
        pagination={podsQuery.pagination}
        itemLabel="Pods"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No pods found"
        emptyDescription="Create a pod to organize employees into operational teams."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search pods"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search by pod name or description..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter pods by status"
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
              <th className="px-5 py-3">Pod Name</th>
              <th className="px-4 py-3">Description</th>
              <th className="px-4 py-3 text-center">Members</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {podsQuery.items.map((pod) => (
              <tr key={pod.pod_id} className="transition hover:bg-slate-50/70">
                <td className="px-5 py-3.5 font-semibold text-slate-900">
                  {pod.pod_name}
                </td>

                <td className="max-w-md px-4 py-3.5 text-slate-600">
                  <p className="line-clamp-2">{pod.description || '—'}</p>
                </td>

                <td className="px-4 py-3.5 text-center">
                  <button
                    type="button"
                    onClick={() => setDetailPod(pod)}
                    className="inline-flex min-w-7 cursor-pointer items-center justify-center rounded-full border border-sky-200 bg-sky-50 px-2.5 py-0.5 font-mono text-xs font-semibold text-sky-700 transition hover:bg-sky-100 tabular-nums"
                  >
                    {pod.member_count}
                  </button>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={pod.status} />
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={pod.pod_name}
                    status={pod.status}
                    statusBusy={actions.statusBusyId === pod.pod_id}
                    onView={() => setDetailPod(pod)}
                    onEdit={() => actions.openEdit(pod)}
                    onToggleStatus={() => actions.toggleStatus(pod)}
                    onDelete={() => actions.openDelete(pod)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <PodFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {detailPod ? (
        <PodDetailModal pod={detailPod} onClose={() => setDetailPod(null)} />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Pod"
          recordTitle={getPodTitle(actions.deleteTarget)}
          recordMeta={`Assigned Members: ${actions.deleteTarget.member_count}`}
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

export default PodsTab;
