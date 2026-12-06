import { useCallback, useState } from 'react';
import { Loader2, Search, UserPlus, Users } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  buildChangedMasterPayload,
  createEmployee,
  deleteEmployee,
  listEmployees,
  listPods,
  MASTER_STATUS_OPTIONS,
  updateEmployee,
} from '../../services/masterDataService';
import EmployeeDetailModal from './EmployeeDetailModal';
import MasterConfirmDeleteDialog from './MasterConfirmDeleteDialog';
import MasterFeedbackBanner from './MasterFeedbackBanner';
import MasterListSection from './MasterListSection';
import MasterModalShell from './MasterModalShell';
import MasterRowActions from './MasterRowActions';
import MasterStatusBadge from './MasterStatusBadge';

const PAGE_SIZE = 15;
const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function EmployeeFormModal({
  mode,
  record,
  pods,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    employee_code: record?.employee_code || '',
    full_name: record?.full_name || '',
    email: record?.email || '',
    phone: record?.phone || '',
    joining_date: record?.joining_date || '',
    pod_id: record?.pod_id ? String(record.pod_id) : '',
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

    const code = formValues.employee_code.trim();
    const fullName = formValues.full_name.trim();
    const email = formValues.email.trim();
    const phone = formValues.phone.trim();

    if (!code) {
      setValidationError('Employee code is required.');
      return;
    }
    if (code.length > 20) {
      setValidationError('Employee code must be at most 20 characters.');
      return;
    }
    if (!fullName) {
      setValidationError('Full name is required.');
      return;
    }
    if (fullName.length > 100) {
      setValidationError('Full name must be at most 100 characters.');
      return;
    }
    if (email && !EMAIL_REGEX.test(email)) {
      setValidationError('Please enter a valid email address.');
      return;
    }
    if (email.length > 150) {
      setValidationError('Email must be at most 150 characters.');
      return;
    }
    if (phone.length > 15) {
      setValidationError('Phone must be at most 15 characters.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedMasterPayload(
        'employee',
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

  const selectablePods = pods.filter(
    (pod) =>
      String(pod.status).toLowerCase() === 'active' ||
      String(pod.pod_id) === formValues.pod_id
  );

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Employee' : 'Add Employee'}
      subtitle={
        isEdit
          ? `Update profile details for ${record.full_name}`
          : 'Create a new employee record in the workforce directory'
      }
      icon={UserPlus}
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
            form="employee-master-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Employee'}</span>
          </button>
        </>
      }
    >
      <form
        id="employee-master-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="emp-code"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Employee Code <span className="text-rose-600">*</span>
            </label>
            <input
              id="emp-code"
              type="text"
              maxLength={20}
              required
              value={formValues.employee_code}
              onChange={(e) => handleFieldChange('employee_code', e.target.value)}
              placeholder="e.g. EMP006"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="emp-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="emp-status"
              value={formValues.status}
              onChange={(e) => handleFieldChange('status', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              {MASTER_STATUS_OPTIONS.map((statusOpt) => (
                <option key={statusOpt} value={statusOpt}>
                  {statusOpt}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label
            htmlFor="emp-name"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Full Name <span className="text-rose-600">*</span>
          </label>
          <input
            id="emp-name"
            type="text"
            maxLength={100}
            required
            value={formValues.full_name}
            onChange={(e) => handleFieldChange('full_name', e.target.value)}
            placeholder="e.g. Priya Sharma"
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="emp-email"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Email
            </label>
            <input
              id="emp-email"
              type="email"
              maxLength={150}
              value={formValues.email}
              onChange={(e) => handleFieldChange('email', e.target.value)}
              placeholder="name@company.com"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="emp-phone"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Phone
            </label>
            <input
              id="emp-phone"
              type="text"
              maxLength={15}
              value={formValues.phone}
              onChange={(e) => handleFieldChange('phone', e.target.value)}
              placeholder="e.g. +91-9876543210"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="emp-joining-date"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Joining Date
            </label>
            <input
              id="emp-joining-date"
              type="date"
              value={formValues.joining_date}
              onChange={(e) => handleFieldChange('joining_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="emp-pod"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Pod
            </label>
            <select
              id="emp-pod"
              value={formValues.pod_id}
              onChange={(e) => handleFieldChange('pod_id', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">Unassigned</option>
              {selectablePods.map((pod) => (
                <option key={pod.pod_id} value={String(pod.pod_id)}>
                  {pod.pod_name}
                  {String(pod.status).toLowerCase() !== 'active'
                    ? ` (${pod.status})`
                    : ''}
                </option>
              ))}
            </select>
          </div>
        </div>
      </form>
    </MasterModalShell>
  );
}

function EmployeesManagerPanel() {
  const [searchInput, setSearchInput] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [podFilter, setPodFilter] = useState('');
  const [page, setPage] = useState(1);
  const [detailEmployee, setDetailEmployee] = useState(null);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const employeesQuery = useMasterListQuery(listEmployees, {
    search: debouncedSearch,
    status: statusFilter,
    pod_id: podFilter ? Number(podFilter) : undefined,
    page,
    page_size: PAGE_SIZE,
  });

  const podsQuery = useMasterListQuery(listPods, {
    page: 1,
    page_size: 200,
  });

  const getEmployeeTitle = useCallback(
    (emp) => (emp ? `${emp.full_name} (${emp.employee_code})` : 'Employee'),
    []
  );

  const actions = useMasterEntityActions({
    entityLabel: 'Employee',
    idField: 'employee_id',
    getRecordTitle: getEmployeeTitle,
    createFn: createEmployee,
    updateFn: updateEmployee,
    deleteFn: deleteEmployee,
    onSuccessReload: () => {
      employeesQuery.reload();
      podsQuery.reload();
    },
  });

  const hasActiveFilters = Boolean(searchInput || statusFilter || podFilter);

  const handleClearFilters = () => {
    setSearchInput('');
    setStatusFilter('');
    setPodFilter('');
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Employees Directory"
        subtitle="Manage employee profiles, pod membership, contact records, and active status."
        icon={Users}
        addLabel="Add Employee"
        onAdd={actions.openCreate}
        onRefresh={() => {
          employeesQuery.reload();
          podsQuery.reload();
        }}
        loading={employeesQuery.loading}
        error={employeesQuery.error}
        items={employeesQuery.items}
        pagination={employeesQuery.pagination}
        itemLabel="Employees"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No employees found"
        emptyDescription="Add your first employee record to begin assigning processes and scheduling rosters."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search employees"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search by employee code, name, or email..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter employees by pod"
              value={podFilter}
              onChange={(e) => {
                setPodFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Pods</option>
              {podsQuery.items.map((pod) => (
                <option key={pod.pod_id} value={String(pod.pod_id)}>
                  {pod.pod_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter employees by status"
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
              <th className="px-5 py-3">Employee</th>
              <th className="px-4 py-3">Contact</th>
              <th className="px-4 py-3">Pod</th>
              <th className="px-4 py-3">Joining Date</th>
              <th className="px-4 py-3 text-center">Assignments</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {employeesQuery.items.map((employee) => (
              <tr
                key={employee.employee_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">
                    {employee.full_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-blue-600">
                    {employee.employee_code}
                  </div>
                </td>

                <td className="px-4 py-3.5 text-slate-600">
                  <div>{employee.email || '—'}</div>
                  {employee.phone ? (
                    <div className="mt-0.5 text-xs text-slate-400 tabular-nums">
                      {employee.phone}
                    </div>
                  ) : null}
                </td>

                <td className="px-4 py-3.5">
                  {employee.pod_name ? (
                    <span className="inline-flex items-center rounded-md border border-sky-200 bg-sky-50 px-2 py-0.5 text-xs font-semibold text-sky-700">
                      {employee.pod_name}
                    </span>
                  ) : (
                    <span className="text-xs text-slate-400">Unassigned</span>
                  )}
                </td>

                <td className="px-4 py-3.5 font-mono text-xs text-slate-600 tabular-nums">
                  {employee.joining_date || '—'}
                </td>

                <td className="px-4 py-3.5 text-center">
                  <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-700 tabular-nums">
                    {employee.assignment_count}
                  </span>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={employee.status} />
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={employee.full_name}
                    status={employee.status}
                    statusBusy={actions.statusBusyId === employee.employee_id}
                    onView={() => setDetailEmployee(employee)}
                    onEdit={() => actions.openEdit(employee)}
                    onToggleStatus={() => actions.toggleStatus(employee)}
                    onDelete={() => actions.openDelete(employee)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <EmployeeFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
          pods={podsQuery.items}
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {detailEmployee ? (
        <EmployeeDetailModal
          employee={detailEmployee}
          onClose={() => setDetailEmployee(null)}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Employee"
          recordTitle={getEmployeeTitle(actions.deleteTarget)}
          recordMeta={`Pod: ${actions.deleteTarget.pod_name || 'Unassigned'} • Assignments: ${actions.deleteTarget.assignment_count}`}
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

export default EmployeesManagerPanel;
