import { useCallback, useState } from 'react';
import { Briefcase, Loader2, Search } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import {
  buildChangedMasterPayload,
  createEmployeeAssignment,
  deleteEmployeeAssignment,
  listBrands,
  listEmployeeAssignments,
  listEmployees,
  listProcesses,
  MASTER_STATUS_OPTIONS,
  updateEmployeeAssignment,
} from '../../services/masterDataService';
import MasterConfirmDeleteDialog from './MasterConfirmDeleteDialog';
import MasterFeedbackBanner from './MasterFeedbackBanner';
import MasterListSection from './MasterListSection';
import MasterModalShell from './MasterModalShell';
import MasterRowActions from './MasterRowActions';
import MasterStatusBadge from './MasterStatusBadge';

const PAGE_SIZE = 15;

function AssignmentFormModal({
  mode,
  record,
  employees,
  brands,
  processes,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    employee_id: record?.employee_id ? String(record.employee_id) : '',
    brand_id: record?.brand_id ? String(record.brand_id) : '',
    process_id: record?.process_id ? String(record.process_id) : '',
    start_date: record?.start_date || '',
    end_date: record?.end_date || '',
    status: record?.status || 'Active',
  }));
  const [validationError, setValidationError] = useState(null);

  const handleFieldChange = (field, value) => {
    setValidationError(null);
    onClearError?.();
    setFormValues((prev) => {
      if (field === 'brand_id') {
        const nextBrandId = value;
        const currentProcess = processes.find(
          (proc) => String(proc.process_id) === prev.process_id
        );
        const keepProcess =
          currentProcess && String(currentProcess.brand_id) === nextBrandId;
        return {
          ...prev,
          brand_id: nextBrandId,
          process_id: keepProcess ? prev.process_id : '',
        };
      }
      return { ...prev, [field]: value };
    });
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy) {
      return;
    }

    const employeeIdNum = Number(formValues.employee_id);
    const brandIdNum = Number(formValues.brand_id);
    const processIdNum = Number(formValues.process_id);

    if (!Number.isInteger(employeeIdNum) || employeeIdNum <= 0) {
      setValidationError('Please select an employee.');
      return;
    }
    if (!Number.isInteger(brandIdNum) || brandIdNum <= 0) {
      setValidationError('Please select a brand.');
      return;
    }
    if (!Number.isInteger(processIdNum) || processIdNum <= 0) {
      setValidationError('Please select a process.');
      return;
    }

    const selectedProcess = processes.find(
      (proc) => proc.process_id === processIdNum
    );
    if (selectedProcess && selectedProcess.brand_id !== brandIdNum) {
      setValidationError(
        'Selected process does not belong to the selected brand.'
      );
      return;
    }

    if (!formValues.start_date) {
      setValidationError('Start date is required.');
      return;
    }
    if (
      formValues.end_date &&
      formValues.end_date < formValues.start_date
    ) {
      setValidationError('End date cannot be earlier than start date.');
      return;
    }

    if (isEdit) {
      const { changedCount, payload } = buildChangedMasterPayload(
        'employeeAssignment',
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

  const selectableEmployees = employees.filter(
    (emp) =>
      String(emp.status).toLowerCase() === 'active' ||
      String(emp.employee_id) === formValues.employee_id
  );

  const selectableBrands = brands.filter(
    (brand) =>
      String(brand.status).toLowerCase() === 'active' ||
      String(brand.brand_id) === formValues.brand_id
  );

  const selectableProcesses = processes.filter((proc) => {
    const matchesBrand = formValues.brand_id
      ? String(proc.brand_id) === formValues.brand_id
      : true;
    const isActiveOrCurrent =
      String(proc.status).toLowerCase() === 'active' ||
      String(proc.process_id) === formValues.process_id;
    return matchesBrand && isActiveOrCurrent;
  });

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Assignment' : 'Add Employee Assignment'}
      subtitle={
        isEdit
          ? `Update process assignment for ${record.employee_name || record.employee_id}`
          : 'Assign an employee to a brand process with effective dates'
      }
      icon={Briefcase}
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
            form="assignment-master-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Changes' : 'Create Assignment'}</span>
          </button>
        </>
      }
    >
      <form
        id="assignment-master-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div>
          <label
            htmlFor="assign-employee"
            className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
          >
            Employee <span className="text-rose-600">*</span>
          </label>
          <select
            id="assign-employee"
            required
            value={formValues.employee_id}
            onChange={(e) => handleFieldChange('employee_id', e.target.value)}
            className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
          >
            <option value="">Select Employee...</option>
            {selectableEmployees.map((emp) => (
              <option key={emp.employee_id} value={String(emp.employee_id)}>
                {emp.full_name} ({emp.employee_code})
                {String(emp.status).toLowerCase() !== 'active'
                  ? ` [${emp.status}]`
                  : ''}
              </option>
            ))}
          </select>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="assign-brand"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Brand <span className="text-rose-600">*</span>
            </label>
            <select
              id="assign-brand"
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
              htmlFor="assign-process"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Process <span className="text-rose-600">*</span>
            </label>
            <select
              id="assign-process"
              required
              value={formValues.process_id}
              onChange={(e) => handleFieldChange('process_id', e.target.value)}
              disabled={!formValues.brand_id}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
            >
              <option value="">
                {formValues.brand_id
                  ? 'Select Process...'
                  : 'Select a brand first'}
              </option>
              {selectableProcesses.map((proc) => (
                <option key={proc.process_id} value={String(proc.process_id)}>
                  {proc.process_name} ({proc.process_code})
                  {String(proc.status).toLowerCase() !== 'active'
                    ? ` [${proc.status}]`
                    : ''}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <label
              htmlFor="assign-start-date"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Start Date <span className="text-rose-600">*</span>
            </label>
            <input
              id="assign-start-date"
              type="date"
              required
              value={formValues.start_date}
              onChange={(e) => handleFieldChange('start_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="assign-end-date"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              End Date
            </label>
            <input
              id="assign-end-date"
              type="date"
              value={formValues.end_date}
              onChange={(e) => handleFieldChange('end_date', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="assign-status"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Status
            </label>
            <select
              id="assign-status"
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
      </form>
    </MasterModalShell>
  );
}

function AssignmentsTab() {
  const [searchInput, setSearchInput] = useState('');
  const [employeeFilter, setEmployeeFilter] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [processFilter, setProcessFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [page, setPage] = useState(1);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const assignmentsQuery = useMasterListQuery(listEmployeeAssignments, {
    search: debouncedSearch,
    employee_id: employeeFilter ? Number(employeeFilter) : undefined,
    brand_id: brandFilter ? Number(brandFilter) : undefined,
    process_id: processFilter ? Number(processFilter) : undefined,
    status: statusFilter,
    page,
    page_size: PAGE_SIZE,
  });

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

  const getAssignmentTitle = useCallback((assignment) => {
    if (!assignment) {
      return 'Assignment';
    }
    const emp = assignment.employee_name || `#${assignment.employee_id}`;
    const proc = assignment.process_name || `#${assignment.process_id}`;
    return `${emp} - ${proc}`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Assignment',
    idField: 'assignment_id',
    getRecordTitle: getAssignmentTitle,
    createFn: createEmployeeAssignment,
    updateFn: updateEmployeeAssignment,
    deleteFn: deleteEmployeeAssignment,
    onSuccessReload: () => {
      assignmentsQuery.reload();
    },
  });

  const filterProcessOptions = processesQuery.items.filter((proc) =>
    brandFilter ? String(proc.brand_id) === brandFilter : true
  );

  const hasActiveFilters = Boolean(
    searchInput ||
      employeeFilter ||
      brandFilter ||
      processFilter ||
      statusFilter
  );

  const handleClearFilters = () => {
    setSearchInput('');
    setEmployeeFilter('');
    setBrandFilter('');
    setProcessFilter('');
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
        title="Employee Assignments"
        subtitle="Manage employee-to-brand process eligibility and effective assignment dates."
        icon={Briefcase}
        addLabel="Add Assignment"
        onAdd={actions.openCreate}
        onRefresh={() => {
          assignmentsQuery.reload();
          employeesQuery.reload();
          brandsQuery.reload();
          processesQuery.reload();
        }}
        loading={assignmentsQuery.loading}
        error={assignmentsQuery.error}
        items={assignmentsQuery.items}
        pagination={assignmentsQuery.pagination}
        itemLabel="Assignments"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No assignments found"
        emptyDescription="Create an assignment linking an employee to a brand and process."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <div className="relative sm:col-span-2">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search employee assignments"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search employee, brand, or process..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter assignments by employee"
              value={employeeFilter}
              onChange={(e) => {
                setEmployeeFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Employees</option>
              {employeesQuery.items.map((emp) => (
                <option key={emp.employee_id} value={String(emp.employee_id)}>
                  {emp.full_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter assignments by brand"
              value={brandFilter}
              onChange={(e) => {
                const nextBrand = e.target.value;
                setBrandFilter(nextBrand);
                if (nextBrand) {
                  const selectedProc = processesQuery.items.find(
                    (p) => String(p.process_id) === processFilter
                  );
                  if (selectedProc && String(selectedProc.brand_id) !== nextBrand) {
                    setProcessFilter('');
                  }
                }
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
              aria-label="Filter assignments by process"
              value={processFilter}
              onChange={(e) => {
                setProcessFilter(e.target.value);
                setPage(1);
              }}
              className="h-9 rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-700 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">All Processes</option>
              {filterProcessOptions.map((proc) => (
                <option key={proc.process_id} value={String(proc.process_id)}>
                  {proc.process_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter assignments by status"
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
              <th className="px-4 py-3">Brand</th>
              <th className="px-4 py-3">Process</th>
              <th className="px-4 py-3">Effective Dates</th>
              <th className="px-4 py-3 text-center">Roster Entries</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {assignmentsQuery.items.map((item) => (
              <tr
                key={item.assignment_id}
                className="transition hover:bg-slate-50/70"
              >
                <td className="px-5 py-3.5">
                  <div className="font-semibold text-slate-900">
                    {item.employee_name}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-blue-600">
                    {item.employee_code}
                  </div>
                </td>

                <td className="px-4 py-3.5">
                  <div className="font-medium text-slate-800">
                    {item.brand_name}
                  </div>
                  <div className="font-mono text-xs text-slate-400">
                    {item.brand_code}
                  </div>
                </td>

                <td className="px-4 py-3.5">
                  <div className="font-medium text-slate-800">
                    {item.process_name}
                  </div>
                  <div className="font-mono text-xs text-slate-400">
                    {item.process_code}
                  </div>
                </td>

                <td className="px-4 py-3.5 font-mono text-xs text-slate-600 tabular-nums">
                  <div>Start: {item.start_date}</div>
                  <div className="mt-0.5 text-slate-400">
                    End: {item.end_date || 'Ongoing'}
                  </div>
                </td>

                <td className="px-4 py-3.5 text-center">
                  <span className="inline-flex min-w-7 items-center justify-center rounded-full border border-indigo-200 bg-indigo-50 px-2 py-0.5 font-mono text-xs font-semibold text-indigo-700 tabular-nums">
                    {item.roster_entry_count}
                  </span>
                </td>

                <td className="px-4 py-3.5">
                  <MasterStatusBadge status={item.status} />
                </td>

                <td className="px-5 py-3.5">
                  <MasterRowActions
                    recordTitle={getAssignmentTitle(item)}
                    status={item.status}
                    statusBusy={actions.statusBusyId === item.assignment_id}
                    onEdit={() => actions.openEdit(item)}
                    onToggleStatus={() => actions.toggleStatus(item)}
                    onDelete={() => actions.openDelete(item)}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <AssignmentFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
          employees={employeesQuery.items}
          brands={brandsQuery.items}
          processes={processesQuery.items}
          busy={actions.formBusy}
          errorMessage={actions.formError}
          onClearError={() => actions.setFormError(null)}
          onSubmit={actions.submitForm}
          onClose={actions.closeFormModal}
        />
      ) : null}

      {actions.deleteTarget ? (
        <MasterConfirmDeleteDialog
          entityLabel="Assignment"
          recordTitle={getAssignmentTitle(actions.deleteTarget)}
          recordMeta={`Brand: ${actions.deleteTarget.brand_name || actions.deleteTarget.brand_id} • Linked Roster Entries: ${actions.deleteTarget.roster_entry_count}`}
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

export default AssignmentsTab;
