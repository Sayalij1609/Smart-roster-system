import { useCallback, useState } from 'react';
import { Info, Loader2, Search, Settings2 } from 'lucide-react';
import { useDebouncedValue } from '../../hooks/useDebouncedValue';
import { useMasterEntityActions } from '../../hooks/useMasterEntityActions';
import { useMasterListQuery } from '../../hooks/useMasterListQuery';
import { listBrands, listProcesses } from '../../services/masterDataService';
import {
  buildChangedOperationalPayload,
  createProcessRule,
  deleteProcessRule,
  listProcessRules,
  OPERATING_TYPE_SUGGESTIONS,
  PG_WEEKDAYS,
  updateProcessRule,
} from '../../services/operationalSetupService';
import MasterConfirmDeleteDialog from '../master/MasterConfirmDeleteDialog';
import MasterFeedbackBanner from '../master/MasterFeedbackBanner';
import MasterListSection from '../master/MasterListSection';
import MasterModalShell from '../master/MasterModalShell';
import MasterRowActions from '../master/MasterRowActions';
import MasterStatusBadge from '../master/MasterStatusBadge';

const PAGE_SIZE = 15;

function buildInitialDayRules(existingDayRules) {
  const byDow = new Map();
  if (Array.isArray(existingDayRules)) {
    for (const item of existingDayRules) {
      byDow.set(Number(item.day_of_week), item);
    }
  }

  return PG_WEEKDAYS.map((wd) => {
    const existing = byDow.get(wd.value);
    if (existing) {
      return {
        day_of_week: wd.value,
        label: wd.label,
        is_operational: Boolean(existing.is_operational),
        minimum_staff: Number(existing.minimum_staff ?? 0),
      };
    }
    if (Array.isArray(existingDayRules) && existingDayRules.length > 0) {
      return {
        day_of_week: wd.value,
        label: wd.label,
        is_operational: false,
        minimum_staff: 0,
      };
    }
    const defaultOpen = wd.value !== 0;
    return {
      day_of_week: wd.value,
      label: wd.label,
      is_operational: defaultOpen,
      minimum_staff: defaultOpen ? 1 : 0,
    };
  });
}

function ProcessRuleFormModal({
  mode,
  record,
  processes,
  busy,
  errorMessage,
  onClearError,
  onSubmit,
  onClose,
}) {
  const isEdit = mode === 'edit';
  const [formValues, setFormValues] = useState(() => ({
    process_id: record?.process_id ? String(record.process_id) : '',
    operating_type: record?.operating_type || 'Weekly',
    effective_from: record?.effective_from || '',
    effective_to: record?.effective_to || '',
    day_rules: buildInitialDayRules(record?.day_rules),
  }));
  const [validationError, setValidationError] = useState(null);

  const handleFieldChange = (field, value) => {
    setValidationError(null);
    onClearError?.();
    setFormValues((prev) => ({ ...prev, [field]: value }));
  };

  const handleDayRuleChange = (dow, patch) => {
    setValidationError(null);
    onClearError?.();
    setFormValues((prev) => ({
      ...prev,
      day_rules: prev.day_rules.map((item) => {
        if (item.day_of_week !== dow) {
          return item;
        }
        const next = { ...item, ...patch };
        if (!next.is_operational) {
          next.minimum_staff = 0;
        }
        return next;
      }),
    }));
  };

  const handleSubmit = async (event) => {
    event.preventDefault();
    if (busy) {
      return;
    }

    const procIdNum = Number(formValues.process_id);
    const opType = formValues.operating_type.trim();

    if (!Number.isInteger(procIdNum) || procIdNum <= 0) {
      setValidationError('Please select a process.');
      return;
    }
    if (!opType) {
      setValidationError('Operating type is required.');
      return;
    }
    if (opType.length > 30) {
      setValidationError('Operating type must be at most 30 characters.');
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

    const cleanDayRules = [];
    for (const row of formValues.day_rules) {
      const minNum = Number(row.minimum_staff);
      if (!Number.isInteger(minNum) || minNum < 0) {
        setValidationError(
          `Minimum staff for ${row.label} must be a non-negative integer.`
        );
        return;
      }
      if (!row.is_operational && minNum !== 0) {
        setValidationError(
          `Closed weekday (${row.label}) must have minimum staff equal to 0.`
        );
        return;
      }
      cleanDayRules.push({
        day_of_week: row.day_of_week,
        is_operational: Boolean(row.is_operational),
        minimum_staff: row.is_operational ? minNum : 0,
      });
    }

    const draftForService = {
      ...formValues,
      day_rules: cleanDayRules,
    };

    if (isEdit) {
      const { changedCount, payload } = buildChangedOperationalPayload(
        'processRule',
        record,
        draftForService
      );
      if (changedCount === 0) {
        setValidationError('No changes detected to update.');
        return;
      }
      await onSubmit(payload);
    } else {
      await onSubmit(draftForService);
    }
  };

  return (
    <MasterModalShell
      title={isEdit ? 'Edit Process Staffing Rule' : 'Add Process Staffing Rule'}
      subtitle={
        isEdit
          ? `Configure staffing targets for ${record.process_name || 'Process'}`
          : 'Define an effective date range and minimum staffing by PostgreSQL weekday'
      }
      icon={Settings2}
      busy={busy}
      errorMessage={validationError || errorMessage}
      maxWidthClass="max-w-2xl"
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
            form="process-rule-form"
            disabled={busy}
            className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-xl bg-gradient-to-r from-blue-600 to-indigo-600 px-4 text-sm font-semibold text-white shadow-xs transition hover:from-blue-700 hover:to-indigo-700 disabled:opacity-60"
          >
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            <span>{isEdit ? 'Save Rule' : 'Create Rule'}</span>
          </button>
        </>
      }
    >
      <form
        id="process-rule-form"
        onSubmit={handleSubmit}
        className="space-y-4"
      >
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="pr-process"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Process <span className="text-rose-600">*</span>
            </label>
            <select
              id="pr-process"
              required
              value={formValues.process_id}
              onChange={(e) => handleFieldChange('process_id', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            >
              <option value="">Select Process...</option>
              {processes.map((proc) => (
                <option key={proc.process_id} value={String(proc.process_id)}>
                  {proc.process_name} ({proc.process_code}) — {proc.brand_name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <label
              htmlFor="pr-op-type"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Operating Type <span className="text-rose-600">*</span>
            </label>
            <input
              id="pr-op-type"
              type="text"
              maxLength={30}
              list="operating-type-suggestions"
              required
              value={formValues.operating_type}
              onChange={(e) => handleFieldChange('operating_type', e.target.value)}
              placeholder="Weekly"
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
            <datalist id="operating-type-suggestions">
              {OPERATING_TYPE_SUGGESTIONS.map((opt) => (
                <option key={opt} value={opt} />
              ))}
            </datalist>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div>
            <label
              htmlFor="pr-from"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective From <span className="text-rose-600">*</span>
            </label>
            <input
              id="pr-from"
              type="date"
              required
              value={formValues.effective_from}
              onChange={(e) => handleFieldChange('effective_from', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>

          <div>
            <label
              htmlFor="pr-to"
              className="mb-1.5 block text-xs font-semibold tracking-wide text-slate-700 uppercase"
            >
              Effective To
            </label>
            <input
              id="pr-to"
              type="date"
              value={formValues.effective_to}
              onChange={(e) => handleFieldChange('effective_to', e.target.value)}
              className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
          </div>
        </div>

        <div className="overflow-hidden rounded-xl border border-slate-200">
          <div className="border-b border-slate-200 bg-slate-50 px-4 py-2.5">
            <h3 className="text-xs font-semibold tracking-wide text-slate-700 uppercase">
              Weekday Operating & Minimum Staffing (PG DOW: Sunday=0 .. Saturday=6)
            </h3>
          </div>
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-white text-xs font-semibold text-slate-500">
              <tr>
                <th className="px-4 py-2">Weekday</th>
                <th className="px-4 py-2">DOW</th>
                <th className="px-4 py-2">Operational</th>
                <th className="px-4 py-2">Minimum Staff</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {formValues.day_rules.map((dayRow) => (
                <tr key={dayRow.day_of_week}>
                  <td className="px-4 py-2 font-medium text-slate-900">
                    {dayRow.label}
                  </td>
                  <td className="px-4 py-2 font-mono text-xs text-slate-500">
                    {dayRow.day_of_week}
                  </td>
                  <td className="px-4 py-2">
                    <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-slate-700">
                      <input
                        type="checkbox"
                        checked={dayRow.is_operational}
                        onChange={(e) =>
                          handleDayRuleChange(dayRow.day_of_week, {
                            is_operational: e.target.checked,
                            minimum_staff: e.target.checked
                              ? Math.max(1, Number(dayRow.minimum_staff || 1))
                              : 0,
                          })
                        }
                        className="h-4 w-4 rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                      />
                      <span>
                        {dayRow.is_operational ? 'Operational' : 'Closed'}
                      </span>
                    </label>
                  </td>
                  <td className="px-4 py-2">
                    <input
                      type="number"
                      min={0}
                      step={1}
                      disabled={!dayRow.is_operational}
                      aria-label={`Minimum staff for ${dayRow.label}`}
                      value={dayRow.minimum_staff}
                      onChange={(e) => {
                        const raw = e.target.value;
                        handleDayRuleChange(dayRow.day_of_week, {
                          minimum_staff: raw === '' ? 0 : Number(raw),
                        });
                      }}
                      className="h-8 w-24 rounded-lg border border-slate-200 bg-white px-2.5 text-sm text-slate-900 tabular-nums focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none disabled:bg-slate-50 disabled:text-slate-400"
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </form>
    </MasterModalShell>
  );
}

function ProcessRulesTab() {
  const [searchInput, setSearchInput] = useState('');
  const [brandFilter, setBrandFilter] = useState('');
  const [processFilter, setProcessFilter] = useState('');
  const [activeOnFilter, setActiveOnFilter] = useState('');
  const [page, setPage] = useState(1);

  const debouncedSearch = useDebouncedValue(searchInput.trim(), 250);

  const rulesQuery = useMasterListQuery(listProcessRules, {
    search: debouncedSearch,
    brand_id: brandFilter ? Number(brandFilter) : undefined,
    process_id: processFilter ? Number(processFilter) : undefined,
    active_on: activeOnFilter,
    page,
    page_size: PAGE_SIZE,
  });

  const brandsQuery = useMasterListQuery(listBrands, {
    page: 1,
    page_size: 200,
  });
  const processesQuery = useMasterListQuery(listProcesses, {
    page: 1,
    page_size: 200,
  });

  const getRuleTitle = useCallback((rule) => {
    if (!rule) {
      return 'Process Staffing Rule';
    }
    return `${rule.process_name || rule.process_id} (${rule.effective_from} to ${rule.effective_to || 'Ongoing'})`;
  }, []);

  const actions = useMasterEntityActions({
    entityLabel: 'Process Staffing Rule',
    idField: 'rule_id',
    getRecordTitle: getRuleTitle,
    createFn: createProcessRule,
    updateFn: updateProcessRule,
    deleteFn: deleteProcessRule,
    onSuccessReload: () => {
      rulesQuery.reload();
    },
  });

  const filterProcessOptions = processesQuery.items.filter((proc) =>
    brandFilter ? String(proc.brand_id) === brandFilter : true
  );

  const hasActiveFilters = Boolean(
    searchInput || brandFilter || processFilter || activeOnFilter
  );

  const handleClearFilters = () => {
    setSearchInput('');
    setBrandFilter('');
    setProcessFilter('');
    setActiveOnFilter('');
    setPage(1);
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-sky-200/80 bg-sky-50/50 px-4 py-3 text-xs text-slate-700">
        <Info className="mt-0.5 h-4 w-4 shrink-0 text-blue-600" />
        <p className="leading-relaxed">
          Process staffing targets determine operational days and required staff
          in Module 2 using PostgreSQL weekday numbering (
          <strong>0 = Sunday</strong>..<strong>6 = Saturday</strong>). Closed days
          require <code className="font-mono text-blue-700">minimum_staff = 0</code>, and overlapping effective periods
          for the same process are prevented.
        </p>
      </div>

      <MasterFeedbackBanner
        feedback={actions.feedback}
        onDismiss={actions.clearFeedback}
      />

      <MasterListSection
        title="Process Staffing Rules"
        subtitle="Manage effective operating periods, open/closed weekdays, and minimum staffing targets."
        icon={Settings2}
        addLabel="Add Staffing Rule"
        onAdd={actions.openCreate}
        onRefresh={() => {
          rulesQuery.reload();
          brandsQuery.reload();
          processesQuery.reload();
        }}
        loading={rulesQuery.loading}
        error={rulesQuery.error}
        items={rulesQuery.items}
        pagination={rulesQuery.pagination}
        itemLabel="Staffing Rules"
        hasActiveFilters={hasActiveFilters}
        onClearFilters={handleClearFilters}
        onPageChange={setPage}
        emptyTitle="No process staffing rules found"
        emptyDescription="Create an effective staffing rule with weekday targets for an operational process."
        filters={
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="relative">
              <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                aria-label="Search process staffing rules"
                value={searchInput}
                onChange={(e) => {
                  setSearchInput(e.target.value);
                  setPage(1);
                }}
                placeholder="Search process or brand..."
                className="h-9 w-full rounded-lg border border-slate-200 bg-white pr-3 pl-9 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
              />
            </div>

            <select
              aria-label="Filter staffing rules by brand"
              value={brandFilter}
              onChange={(e) => {
                const nextBrand = e.target.value;
                setBrandFilter(nextBrand);
                if (nextBrand && processFilter) {
                  const selProc = processesQuery.items.find(
                    (p) => String(p.process_id) === processFilter
                  );
                  if (selProc && String(selProc.brand_id) !== nextBrand) {
                    setProcessFilter('');
                  }
                }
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
              aria-label="Filter staffing rules by process"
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

            <input
              type="date"
              aria-label="Filter rules effective on date"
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
              <th className="px-5 py-3">Process & Brand</th>
              <th className="px-4 py-3">Operating Type</th>
              <th className="px-4 py-3">Effective Dates</th>
              <th className="px-4 py-3">Weekday Staffing (Sun–Sat)</th>
              <th className="px-5 py-3 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100 bg-white">
            {rulesQuery.items.map((rule) => {
              const dayByDow = new Map(
                (rule.day_rules || []).map((dr) => [dr.day_of_week, dr])
              );
              return (
                <tr
                  key={rule.rule_id}
                  className="transition hover:bg-slate-50/70"
                >
                  <td className="px-5 py-3.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-slate-900">
                        {rule.process_name}
                      </span>
                      <MasterStatusBadge status={rule.process_status} />
                    </div>
                    <div className="mt-0.5 text-xs text-slate-500">
                      <span className="font-mono">{rule.process_code}</span> •{' '}
                      {rule.brand_name}
                    </div>
                  </td>

                  <td className="px-4 py-3.5">
                    <span className="inline-flex rounded-md border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-slate-700">
                      {rule.operating_type}
                    </span>
                  </td>

                  <td className="px-4 py-3.5 text-xs text-slate-700 tabular-nums">
                    <div>From: {rule.effective_from}</div>
                    <div className="mt-0.5 text-slate-500">
                      To: {rule.effective_to || 'Ongoing'}
                    </div>
                  </td>

                  <td className="px-4 py-3.5">
                    <div className="flex flex-wrap gap-1">
                      {PG_WEEKDAYS.map((wd) => {
                        const dayRule = dayByDow.get(wd.value);
                        const isOp = dayRule ? dayRule.is_operational : false;
                        const labelVal = !dayRule
                          ? '—'
                          : isOp
                            ? dayRule.minimum_staff
                            : 'Off';
                        return (
                          <span
                            key={wd.value}
                            title={`${wd.label} (DOW ${wd.value}): ${isOp ? `${dayRule.minimum_staff} min staff` : dayRule ? 'Closed' : 'Not configured'}`}
                            className={`inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[11px] font-medium tabular-nums ${
                              isOp
                                ? 'border-emerald-200 bg-emerald-50 text-emerald-800'
                                : 'border-slate-200 bg-slate-50 text-slate-500'
                            }`}
                          >
                            <span>{wd.short}:</span>
                            <span className="font-semibold">{labelVal}</span>
                          </span>
                        );
                      })}
                    </div>
                  </td>

                  <td className="px-5 py-3.5">
                    <MasterRowActions
                      recordTitle={getRuleTitle(rule)}
                      status={rule.process_status}
                      onEdit={() => actions.openEdit(rule)}
                      onDelete={() => actions.openDelete(rule)}
                    />
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </MasterListSection>

      {actions.formModal ? (
        <ProcessRuleFormModal
          mode={actions.formModal.mode}
          record={actions.formModal.record}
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
          entityLabel="Process Staffing Rule"
          recordTitle={getRuleTitle(actions.deleteTarget)}
          recordMeta={`Brand: ${actions.deleteTarget.brand_name} • Operational Days: ${actions.deleteTarget.operational_days_count}/7`}
          status={actions.deleteTarget.process_status}
          busy={actions.deleteBusy}
          error={actions.deleteError}
          onConfirmDelete={actions.confirmDelete}
          onClose={actions.closeDelete}
        />
      ) : null}
    </div>
  );
}

export default ProcessRulesTab;
