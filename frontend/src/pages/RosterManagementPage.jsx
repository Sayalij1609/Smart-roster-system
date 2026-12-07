import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeftRight,
  CalendarRange,
  CheckCircle2,
  ClipboardCheck,
  Copy,
  Download,
  FileSpreadsheet,
  History,
  Loader2,
  Lock,
  Plus,
  Scale,
  Send,
  ShieldCheck,
  Sparkles,
  UserCheck,
  X,
} from 'lucide-react';
import AddRosterEntryModal from '../components/roster/AddRosterEntryModal';
import AmendPublishedEntryModal from '../components/roster/AmendPublishedEntryModal';
import BackupRecommendationsModal from '../components/roster/BackupRecommendationsModal';
import CreateDraftRosterModal from '../components/roster/CreateDraftRosterModal';
import DeleteRosterEntryDialog from '../components/roster/DeleteRosterEntryDialog';
import EditRosterEntryModal from '../components/roster/EditRosterEntryModal';
import MonthlyPreviewModal from '../components/roster/MonthlyPreviewModal';
import PlanComparisonModal from '../components/roster/PlanComparisonModal';
import RosterAiAnalysisModal from '../components/roster/RosterAiAnalysisModal';
import RosterApprovalModal from '../components/roster/RosterApprovalModal';
import RosterEntriesTable from '../components/roster/RosterEntriesTable';
import RosterFiltersBar from '../components/roster/RosterFiltersBar';
import RosterPagination from '../components/roster/RosterPagination';
import RosterSelectorBar from '../components/roster/RosterSelectorBar';
import RosterStatusTransitionDialog from '../components/roster/RosterStatusTransitionDialog';
import WeeklyOffEquityModal from '../components/roster/WeeklyOffEquityModal';
import {
  exportRoster,
  getRosterEntries,
  listRosters,
  parseRosterApiError,
} from '../services/rosterService';
import {
  ALLOWED_SCHEDULE_STATUSES,
  formatRosterMonthName,
  parsePositiveInt,
} from '../utils/rosterUtils';

const DEFAULT_FILTERS = {
  roster_date: '',
  start_date: '',
  end_date: '',
  employee_id: '',
  process_id: '',
  brand_id: '',
  schedule_status: '',
  page_size: '50',
};

function validateOptionalYearInput(rawYear) {
  const trimmed = String(rawYear ?? '').trim();
  if (!trimmed) {
    return { value: null, error: null };
  }
  if (!/^\d{4}$/.test(trimmed)) {
    return {
      value: null,
      error: 'Year filter must be a 4-digit integer between 2000 and 2100.',
    };
  }
  const parsed = Number(trimmed);
  if (parsed < 2000 || parsed > 2100) {
    return {
      value: null,
      error: 'Year filter must be between 2000 and 2100.',
    };
  }
  return { value: parsed, error: null };
}

function validateFilterValues(filters) {
  if (filters.roster_date && (filters.start_date || filters.end_date)) {
    return {
      normalized: null,
      error:
        'Exact Date cannot be combined with Start Date or End Date. Clear one before applying.',
    };
  }

  if (
    filters.start_date &&
    filters.end_date &&
    filters.start_date > filters.end_date
  ) {
    return {
      normalized: null,
      error: 'End Date must be on or after Start Date.',
    };
  }

  const employeeParsed = parsePositiveInt(filters.employee_id, 'Employee ID');
  if (employeeParsed.error) {
    return { normalized: null, error: employeeParsed.error };
  }

  const processParsed = parsePositiveInt(filters.process_id, 'Process ID');
  if (processParsed.error) {
    return { normalized: null, error: processParsed.error };
  }

  const brandParsed = parsePositiveInt(filters.brand_id, 'Brand ID');
  if (brandParsed.error) {
    return { normalized: null, error: brandParsed.error };
  }

  if (
    filters.schedule_status &&
    !ALLOWED_SCHEDULE_STATUSES.has(filters.schedule_status)
  ) {
    return {
      normalized: null,
      error: 'Selected schedule status is not valid.',
    };
  }

  const pageSizeParsed = parsePositiveInt(filters.page_size || '50', 'Page Size');
  if (
    pageSizeParsed.error ||
    !pageSizeParsed.value ||
    pageSizeParsed.value > 200
  ) {
    return {
      normalized: null,
      error: 'Page Size must be between 1 and 200.',
    };
  }

  return {
    normalized: {
      roster_date: filters.roster_date || '',
      start_date: filters.start_date || '',
      end_date: filters.end_date || '',
      employee_id: employeeParsed.value ?? '',
      process_id: processParsed.value ?? '',
      brand_id: brandParsed.value ?? '',
      schedule_status: filters.schedule_status || '',
      page_size: pageSizeParsed.value,
    },
    error: null,
  };
}

function checkHasAnyFilter(filters) {
  return Boolean(
    filters.roster_date ||
      filters.start_date ||
      filters.end_date ||
      filters.employee_id ||
      filters.process_id ||
      filters.brand_id ||
      filters.schedule_status ||
      String(filters.page_size) !== '50'
  );
}

function resolveInitialRosterId(propRosterId) {
  if (propRosterId) {
    const parsed = Number(propRosterId);
    if (Number.isInteger(parsed) && parsed > 0) {
      return parsed;
    }
  }
  if (typeof window !== 'undefined') {
    const param = new URLSearchParams(window.location.search).get('roster_id');
    if (param && /^\d+$/.test(param.trim()) && Number(param) > 0) {
      return Number(param.trim());
    }
  }
  return null;
}

function RosterManagementPage({ initialRosterId = null }) {
  const [resolvedInitialRosterId] = useState(() =>
    resolveInitialRosterId(initialRosterId)
  );
  const [filterMonth, setFilterMonth] = useState('');
  const [filterYear, setFilterYear] = useState('');
  const [filterStatus, setFilterStatus] = useState('');
  const [rosterListRefreshTick, setRosterListRefreshTick] = useState(0);

  const [rosterListResult, setRosterListResult] = useState({
    listKey: null,
    rosters: [],
    errorInfo: null,
  });

  const [rosterIdInput, setRosterIdInput] = useState(() =>
    resolvedInitialRosterId ? String(resolvedInitialRosterId) : ''
  );
  const [selectorError, setSelectorError] = useState(null);

  const [draftFilters, setDraftFilters] = useState(DEFAULT_FILTERS);
  const [filterError, setFilterError] = useState(null);

  const [committedQuery, setCommittedQuery] = useState(() =>
    resolvedInitialRosterId
      ? {
          roster_id: resolvedInitialRosterId,
          ...DEFAULT_FILTERS,
          page_size: 50,
          page: 1,
          refreshNonce: 1,
        }
      : null
  );
  const [fetchResult, setFetchResult] = useState({
    queryKey: null,
    data: null,
    errorInfo: null,
  });

  const [isCreateRosterOpen, setIsCreateRosterOpen] = useState(false);
  const [isPreviewModalOpen, setIsPreviewModalOpen] = useState(false);
  const [transitionTargetStatus, setTransitionTargetStatus] = useState(null);
  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [editingEntry, setEditingEntry] = useState(null);
  const [deletingEntry, setDeletingEntry] = useState(null);
  const [successBanner, setSuccessBanner] = useState(null);
  const [exportBusyFormat, setExportBusyFormat] = useState(null);
  const [exportError, setExportError] = useState(null);
  const [isBackupModalOpen, setIsBackupModalOpen] = useState(false);
  const [isCompareModalOpen, setIsCompareModalOpen] = useState(false);
  const [isEquityModalOpen, setIsEquityModalOpen] = useState(false);
  const [isAiAnalysisOpen, setIsAiAnalysisOpen] = useState(false);
  const [previewStrategyOverride, setPreviewStrategyOverride] = useState(null);
  const [approvalModalAction, setApprovalModalAction] = useState(null);
  const [amendingEntry, setAmendingEntry] = useState(null);

  const rosterListRequestIdRef = useRef(0);
  const requestIdRef = useRef(0);

  const yearFilterCheck = validateOptionalYearInput(filterYear);
  const listKey =
    yearFilterCheck.error === null
      ? JSON.stringify({
          month: filterMonth ? Number(filterMonth) : null,
          year: yearFilterCheck.value,
          roster_status: filterStatus || null,
          tick: rosterListRefreshTick,
        })
      : null;

  const loadingRosters = Boolean(listKey && rosterListResult.listKey !== listKey);
  const availableRosters =
    listKey && rosterListResult.listKey === listKey
      ? rosterListResult.rosters
      : rosterListResult.rosters;
  const rosterListError =
    listKey && rosterListResult.listKey === listKey
      ? rosterListResult.errorInfo
      : null;

  useEffect(() => {
    if (!listKey) {
      rosterListRequestIdRef.current += 1;
      return undefined;
    }

    const controller = new AbortController();
    const requestId = rosterListRequestIdRef.current + 1;
    rosterListRequestIdRef.current = requestId;

    listRosters(
      {
        month: filterMonth ? Number(filterMonth) : undefined,
        year: yearFilterCheck.value ?? undefined,
        roster_status: filterStatus || undefined,
        page: 1,
        page_size: 200,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (
          controller.signal.aborted ||
          rosterListRequestIdRef.current !== requestId
        ) {
          return;
        }
        setRosterListResult({
          listKey,
          rosters: data.rosters || [],
          errorInfo: null,
        });
      })
      .catch((error) => {
        if (
          controller.signal.aborted ||
          rosterListRequestIdRef.current !== requestId
        ) {
          return;
        }
        const parsed = parseRosterApiError(error);
        if (parsed.isCanceled) {
          return;
        }
        setRosterListResult({
          listKey,
          rosters: [],
          errorInfo: parsed,
        });
      });

    return () => {
      controller.abort();
    };
  }, [listKey, filterMonth, yearFilterCheck.value, filterStatus]);

  const queryKey = committedQuery ? JSON.stringify(committedQuery) : null;
  const loading = Boolean(queryKey && fetchResult.queryKey !== queryKey);

  useEffect(() => {
    if (!committedQuery || !queryKey) {
      return undefined;
    }

    const controller = new AbortController();
    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;

    const apiParams = {
      roster_id: committedQuery.roster_id,
      roster_date: committedQuery.roster_date || undefined,
      start_date: committedQuery.start_date || undefined,
      end_date: committedQuery.end_date || undefined,
      employee_id: committedQuery.employee_id || undefined,
      process_id: committedQuery.process_id || undefined,
      brand_id: committedQuery.brand_id || undefined,
      schedule_status: committedQuery.schedule_status || undefined,
      page: committedQuery.page,
      page_size: committedQuery.page_size,
    };

    getRosterEntries(apiParams, { signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted || requestIdRef.current !== requestId) {
          return;
        }
        if (
          data.entries?.length === 0 &&
          data.page > 1 &&
          data.total_count > 0 &&
          data.total_pages > 0 &&
          data.page > data.total_pages
        ) {
          setCommittedQuery((prev) =>
            prev && prev.page === committedQuery.page
              ? {
                  ...prev,
                  page: data.total_pages,
                  refreshNonce: prev.refreshNonce + 1,
                }
              : prev
          );
          return;
        }
        setFetchResult({
          queryKey,
          data,
          errorInfo: null,
        });
      })
      .catch((error) => {
        if (controller.signal.aborted || requestIdRef.current !== requestId) {
          return;
        }
        const parsed = parseRosterApiError(error);
        if (parsed.isCanceled) {
          return;
        }
        setFetchResult({
          queryKey,
          data: null,
          errorInfo: parsed,
        });
      });

    return () => {
      controller.abort();
    };
  }, [committedQuery, queryKey]);

  const currentMatch =
    queryKey && fetchResult.queryKey === queryKey ? fetchResult : null;

  const sameRosterPreviousData =
    loading &&
    committedQuery &&
    fetchResult.data &&
    fetchResult.data.roster_id === committedQuery.roster_id
      ? fetchResult.data
      : null;

  const rosterData = currentMatch?.data ?? sameRosterPreviousData;
  const errorInfo = currentMatch?.errorInfo ?? null;

  const commitRosterById = (numericRosterId) => {
    const filterValidation = validateFilterValues(draftFilters);
    if (filterValidation.error || !filterValidation.normalized) {
      setFilterError(filterValidation.error);
      return;
    }

    setSelectorError(null);
    setFilterError(null);
    setSuccessBanner(null);
    setIsAddModalOpen(false);
    setEditingEntry(null);
    setDeletingEntry(null);
    setTransitionTargetStatus(null);
    setRosterIdInput(String(numericRosterId));
    setCommittedQuery((prev) => ({
      roster_id: numericRosterId,
      ...filterValidation.normalized,
      page: 1,
      refreshNonce: (prev?.refreshNonce ?? 0) + 1,
    }));
  };

  const handleSelectRosterFromDropdown = (rawId) => {
    if (!rawId) {
      handleClearRoster();
      return;
    }
    const parsed = parsePositiveInt(rawId, 'Roster ID', { required: true });
    if (parsed.error || !parsed.value) {
      setSelectorError(parsed.error);
      return;
    }
    commitRosterById(parsed.value);
  };

  const handleSubmitManualRosterId = () => {
    const rosterIdTrimmed = String(rosterIdInput).trim();
    if (!rosterIdTrimmed) {
      setSelectorError('Select a roster from the dropdown or enter a numeric Roster ID.');
      return;
    }

    const rosterValidation = parsePositiveInt(rosterIdTrimmed, 'Roster ID', {
      required: true,
    });
    if (rosterValidation.error || !rosterValidation.value) {
      setSelectorError(rosterValidation.error);
      return;
    }

    commitRosterById(rosterValidation.value);
  };

  const handleClearRoster = () => {
    requestIdRef.current += 1;
    setRosterIdInput('');
    setSelectorError(null);
    setFilterError(null);
    setSuccessBanner(null);
    setIsAddModalOpen(false);
    setEditingEntry(null);
    setDeletingEntry(null);
    setTransitionTargetStatus(null);
    setCommittedQuery(null);
    setFetchResult({
      queryKey: null,
      data: null,
      errorInfo: null,
    });
  };

  const handleRosterCreated = (createdRoster) => {
    setIsCreateRosterOpen(false);
    setFilterMonth('');
    setFilterYear('');
    setFilterStatus('');
    setRosterListRefreshTick((prev) => prev + 1);
    setSelectorError(null);
    setFilterError(null);
    setRosterIdInput(String(createdRoster.roster_id));
    setDraftFilters(DEFAULT_FILTERS);
    setCommittedQuery((prev) => ({
      roster_id: createdRoster.roster_id,
      roster_date: '',
      start_date: '',
      end_date: '',
      employee_id: '',
      process_id: '',
      brand_id: '',
      schedule_status: '',
      page_size: 50,
      page: 1,
      refreshNonce: (prev?.refreshNonce ?? 0) + 1,
    }));
    setSuccessBanner({
      type: 'roster',
      roster_id: createdRoster.roster_id,
      month: createdRoster.month,
      year: createdRoster.year,
      version: createdRoster.version,
      roster_status: createdRoster.roster_status,
      message: createdRoster.message || 'Draft roster created successfully.',
    });
  };

  const handleRosterGenerated = (generatedResult) => {
    setIsPreviewModalOpen(false);
    setRosterListRefreshTick((prev) => prev + 1);
    setDraftFilters(DEFAULT_FILTERS);
    setFilterError(null);
    setSuccessBanner({
      type: 'generated',
      roster_id: generatedResult.roster_id,
      month: generatedResult.month,
      year: generatedResult.year,
      version: generatedResult.version,
      roster_status: generatedResult.roster_status,
      created_entries_count: generatedResult.created_entries_count,
      total_shortage: generatedResult.total_shortage,
      message: generatedResult.message,
    });
    setCommittedQuery((prev) =>
      prev
        ? {
            roster_id: prev.roster_id,
            roster_date: '',
            start_date: '',
            end_date: '',
            employee_id: '',
            process_id: '',
            brand_id: '',
            schedule_status: '',
            page_size: prev.page_size || 50,
            page: 1,
            refreshNonce: prev.refreshNonce + 1,
          }
        : null
    );
  };

  const handleStatusTransitionSuccess = (updatedRoster) => {
    setTransitionTargetStatus(null);
    setRosterListRefreshTick((prev) => prev + 1);
    setSuccessBanner({
      type: 'roster',
      roster_id: updatedRoster.roster_id,
      month: updatedRoster.month,
      year: updatedRoster.year,
      version: updatedRoster.version,
      roster_status: updatedRoster.roster_status,
      message: updatedRoster.message,
    });
    setCommittedQuery((prev) =>
      prev ? { ...prev, refreshNonce: prev.refreshNonce + 1 } : null
    );
  };

  const handleOpenAddModal = () => {
    if (!rosterData || rosterData.roster_status !== 'Draft') {
      return;
    }
    setSuccessBanner(null);
    setEditingEntry(null);
    setDeletingEntry(null);
    setIsAddModalOpen(true);
  };

  const handleEntryCreated = (createdEntry) => {
    setIsAddModalOpen(false);
    setSuccessBanner(createdEntry);
    setRosterListRefreshTick((prev) => prev + 1);
    setCommittedQuery((prev) =>
      prev ? { ...prev, refreshNonce: prev.refreshNonce + 1 } : null
    );
  };

  const handleOpenEditModal = (entry) => {
    if (!rosterData || rosterData.roster_status !== 'Draft') {
      return;
    }
    setSuccessBanner(null);
    setIsAddModalOpen(false);
    setDeletingEntry(null);
    setEditingEntry(entry);
  };

  const handleEntryUpdated = (updatedEntry) => {
    setEditingEntry(null);
    setSuccessBanner(updatedEntry);
    setCommittedQuery((prev) =>
      prev ? { ...prev, refreshNonce: prev.refreshNonce + 1 } : null
    );
  };

  const handleOpenDeleteModal = (entry) => {
    if (!rosterData || rosterData.roster_status !== 'Draft') {
      return;
    }
    setSuccessBanner(null);
    setIsAddModalOpen(false);
    setEditingEntry(null);
    setDeletingEntry(entry);
  };

  const handleEntryDeleted = (deletedResult, targetEntry) => {
    setDeletingEntry(null);
    setRosterListRefreshTick((prev) => prev + 1);
    setSuccessBanner({
      ...deletedResult,
      roster_date: targetEntry?.roster_date,
      employee_id: targetEntry?.employee?.employee_id,
      employee_name: targetEntry?.employee?.full_name,
      assignment_id: targetEntry?.assignment?.assignment_id,
      schedule_status: targetEntry?.schedule_status,
    });

    const willEmptyCurrentPage = Boolean(
      rosterData &&
        rosterData.entries?.length <= 1 &&
        committedQuery &&
        committedQuery.page > 1
    );

    setCommittedQuery((prev) =>
      prev
        ? {
            ...prev,
            page: willEmptyCurrentPage
              ? Math.max(1, prev.page - 1)
              : prev.page,
            refreshNonce: prev.refreshNonce + 1,
          }
        : null
    );
  };

  const handleRefresh = () => {
    setRosterListRefreshTick((prev) => prev + 1);
    if (!committedQuery) {
      return;
    }
    setCommittedQuery((prev) =>
      prev ? { ...prev, refreshNonce: prev.refreshNonce + 1 } : null
    );
  };

  const handleExportRoster = async (format) => {
    if (!rosterData || exportBusyFormat) {
      return;
    }
    setExportError(null);
    setExportBusyFormat(format);
    try {
      const filters = {
        roster_date: committedQuery?.roster_date || undefined,
        start_date: committedQuery?.start_date || undefined,
        end_date: committedQuery?.end_date || undefined,
        employee_id: committedQuery?.employee_id || undefined,
        process_id: committedQuery?.process_id || undefined,
        brand_id: committedQuery?.brand_id || undefined,
        schedule_status: committedQuery?.schedule_status || undefined,
      };
      const result = await exportRoster(rosterData.roster_id, format, filters);
      if (format === 'tsv') {
        if (navigator?.clipboard?.writeText) {
          await navigator.clipboard.writeText(result.text);
        }
        setSuccessBanner({
          type: 'roster',
          message: `Copied ${result.rowCount} roster row(s) as Google Sheets-ready TSV to your clipboard (paste into sheets.new, or import the CSV download).`,
          roster_id: rosterData.roster_id,
          month: rosterData.month,
          year: rosterData.year,
          version: rosterData.version,
          roster_status: rosterData.roster_status,
        });
      } else {
        setSuccessBanner({
          type: 'roster',
          message: `Downloaded ${result.filename} (${result.rowCount} ${result.rowCount === 1 ? 'row' : 'rows'}).`,
          roster_id: rosterData.roster_id,
          month: rosterData.month,
          year: rosterData.year,
          version: rosterData.version,
          roster_status: rosterData.roster_status,
        });
      }
    } catch (error) {
      const parsed = parseRosterApiError(error);
      if (!parsed.isCanceled) {
        setExportError(parsed.message || 'Unable to export roster.');
      }
    } finally {
      setExportBusyFormat(null);
    }
  };

  const handleFilterChange = (field, value) => {
    setFilterError(null);
    setDraftFilters((prev) => ({
      ...prev,
      [field]: value,
    }));
  };

  const handlePageSizeChange = (newSize) => {
    setFilterError(null);
    setDraftFilters((prev) => ({
      ...prev,
      page_size: newSize,
    }));

    const parsedSize = parsePositiveInt(newSize, 'Page Size');
    if (
      committedQuery &&
      !parsedSize.error &&
      parsedSize.value &&
      parsedSize.value <= 200
    ) {
      setCommittedQuery((prev) =>
        prev
          ? {
              ...prev,
              page_size: parsedSize.value,
              page: 1,
              refreshNonce: prev.refreshNonce + 1,
            }
          : null
      );
    }
  };

  const handleApplyFilters = () => {
    if (!committedQuery) {
      return;
    }

    const filterValidation = validateFilterValues(draftFilters);
    if (filterValidation.error || !filterValidation.normalized) {
      setFilterError(filterValidation.error);
      return;
    }

    setFilterError(null);
    setCommittedQuery((prev) =>
      prev
        ? {
            roster_id: prev.roster_id,
            ...filterValidation.normalized,
            page: 1,
            refreshNonce: prev.refreshNonce + 1,
          }
        : null
    );
  };

  const handleClearFilters = () => {
    setFilterError(null);
    setDraftFilters(DEFAULT_FILTERS);

    if (!committedQuery) {
      return;
    }

    setCommittedQuery((prev) =>
      prev
        ? {
            roster_id: prev.roster_id,
            roster_date: '',
            start_date: '',
            end_date: '',
            employee_id: '',
            process_id: '',
            brand_id: '',
            schedule_status: '',
            page_size: 50,
            page: 1,
            refreshNonce: prev.refreshNonce + 1,
          }
        : null
    );
  };

  const handlePageChange = (nextPage) => {
    if (!committedQuery || nextPage < 1) {
      return;
    }
    setCommittedQuery((prev) =>
      prev
        ? {
            ...prev,
            page: nextPage,
            refreshNonce: prev.refreshNonce + 1,
          }
        : null
    );
  };

  const hasActiveDraftOrCommittedFilters = Boolean(
    checkHasAnyFilter(draftFilters) ||
      (committedQuery && checkHasAnyFilter(committedQuery))
  );

  const hasCommittedActiveFilters = Boolean(
    committedQuery && checkHasAnyFilter(committedQuery)
  );

  const handleApplyComparedStrategy = (strategyKey) => {
    const strategyPresetMap = {
      baseline_fairness: {
        weeklyOffMode: 'strict_rules',
        weeklyOffsPerWeek: 1,
        usePreferences: false,
      },
      fair_rotating_offs: {
        weeklyOffMode: 'fair_rotating',
        weeklyOffsPerWeek: 1,
        usePreferences: false,
      },
      preference_weighted: {
        weeklyOffMode: 'fair_rotating',
        weeklyOffsPerWeek: 1,
        usePreferences: true,
      },
    };
    const preset = strategyPresetMap[strategyKey];
    if (!preset || !rosterData || rosterData.roster_status !== 'Draft' || rosterData.total_count !== 0) {
      return;
    }
    setPreviewStrategyOverride(preset);
    setIsCompareModalOpen(false);
    setIsPreviewModalOpen(true);
  };

  return (
    <div className="space-y-6">
      <RosterSelectorBar
        filterMonth={filterMonth}
        filterYear={filterYear}
        filterStatus={filterStatus}
        rosters={availableRosters}
        loadingRosters={loadingRosters}
        rosterListError={rosterListError}
        selectedRosterId={committedQuery?.roster_id ?? null}
        rosterIdInput={rosterIdInput}
        validationError={selectorError || yearFilterCheck.error}
        loadedRoster={rosterData}
        hasCommittedRoster={Boolean(committedQuery)}
        loadingEntries={loading}
        onFilterMonthChange={(nextMonth) => {
          setSelectorError(null);
          setFilterMonth(nextMonth);
        }}
        onFilterYearChange={(nextYear) => {
          setSelectorError(null);
          setFilterYear(nextYear);
        }}
        onFilterStatusChange={(nextStatus) => {
          setSelectorError(null);
          setFilterStatus(nextStatus);
        }}
        onSelectRosterFromDropdown={handleSelectRosterFromDropdown}
        onRosterIdInputChange={(nextId) => {
          setSelectorError(null);
          setRosterIdInput(nextId);
        }}
        onSubmitManualRosterId={handleSubmitManualRosterId}
        onClearRoster={handleClearRoster}
        onRefresh={handleRefresh}
        onOpenCreateRoster={() => {
          setSuccessBanner(null);
          setIsCreateRosterOpen(true);
        }}
        onOpenComparePlans={() => {
          setIsCompareModalOpen(true);
        }}
      />

      {!committedQuery && !loading && (
        <section className="rounded-2xl border border-slate-200 bg-gradient-to-b from-white to-sky-50/35 p-8 text-center shadow-xs">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-blue-200 bg-blue-50 text-blue-600">
            <CalendarRange className="h-6 w-6" />
          </div>
          <h3 className="mt-3 text-base font-bold text-slate-900">
            Select or Create a Roster to Manage Entries
          </h3>
          <p className="mx-auto mt-1.5 max-w-lg text-sm text-slate-600">
            Choose an existing roster from the dropdown above or click{' '}
            <strong className="font-semibold text-blue-700">
              Create Draft Roster
            </strong>{' '}
            to begin scheduling shifts, filtering entries, and managing roster
            status lifecycle.
          </p>
        </section>
      )}

      {committedQuery && (
        <RosterFiltersBar
          filters={draftFilters}
          validationError={filterError}
          disabled={!committedQuery}
          loading={loading}
          hasActiveFilters={hasActiveDraftOrCommittedFilters}
          onFilterChange={handleFilterChange}
          onPageSizeChange={handlePageSizeChange}
          onApplyFilters={handleApplyFilters}
          onClearFilters={handleClearFilters}
        />
      )}

      {loading && !rosterData && (
        <section className="flex items-center justify-center gap-3 rounded-xl border border-slate-200 bg-white p-10 text-sm font-medium text-slate-600 shadow-xs">
          <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
          <span>Loading roster #{committedQuery?.roster_id} entries...</span>
        </section>
      )}

      {errorInfo && (
        <section
          role="alert"
          className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 p-5 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
            <div>
              <h3 className="text-sm font-semibold text-rose-900">
                {errorInfo.status === 404
                  ? 'Roster Not Found'
                  : errorInfo.status === 400 || errorInfo.status === 422
                    ? 'Invalid Roster Query Parameters'
                    : 'Unable to Load Roster Entries'}
              </h3>
              <p className="mt-1 text-sm text-rose-800">{errorInfo.message}</p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            className="inline-flex h-9 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-rose-300 bg-white px-3.5 text-xs font-semibold text-rose-700 transition hover:bg-rose-100"
          >
            Retry Request
          </button>
        </section>
      )}

      {rosterData && (
        <>
          {exportError && (
            <section
              role="alert"
              className="flex items-start justify-between gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-900"
            >
              <div className="flex items-start gap-2.5">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
                <p className="font-medium">{exportError}</p>
              </div>
              <button
                type="button"
                onClick={() => setExportError(null)}
                aria-label="Dismiss export error"
                className="inline-flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-md text-rose-700 transition hover:bg-rose-100"
              >
                <X className="h-4 w-4" />
              </button>
            </section>
          )}

          {successBanner && (
            <section
              role="status"
              className="flex items-start justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900"
            >
              <div className="flex items-start gap-2.5">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-700" />
                <div>
                  <p className="font-semibold">
                    {successBanner.message || 'Operation completed successfully.'}
                  </p>
                  <p className="mt-0.5 text-xs text-emerald-800 tabular-nums">
                    {successBanner.type === 'generated' ? (
                      <>
                        Roster #{successBanner.roster_id} •{' '}
                        {formatRosterMonthName(successBanner.month)}{' '}
                        {successBanner.year} • v{successBanner.version} • Saved{' '}
                        {successBanner.created_entries_count} generated{' '}
                        {successBanner.created_entries_count === 1
                          ? 'entry'
                          : 'entries'}
                        {Number(successBanner.total_shortage ?? 0) > 0
                          ? ` • Remaining shortage: ${successBanner.total_shortage}`
                          : ' • Fully staffed'}
                      </>
                    ) : successBanner.type === 'roster' ? (
                      <>
                        Roster #{successBanner.roster_id} •{' '}
                        {formatRosterMonthName(successBanner.month)}{' '}
                        {successBanner.year} • v{successBanner.version} • Status:{' '}
                        {successBanner.roster_status}
                      </>
                    ) : (
                      <>
                        Entry #{successBanner.entry_id}
                        {successBanner.roster_date &&
                          ` • Date: ${successBanner.roster_date}`}
                        {successBanner.employee_name
                          ? ` • ${successBanner.employee_name}${
                              successBanner.employee_id
                                ? ` (#${successBanner.employee_id})`
                                : ''
                            }`
                          : successBanner.employee_id
                            ? ` • Employee #${successBanner.employee_id}`
                            : ''}
                        {successBanner.assignment_id &&
                          ` • Assignment #${successBanner.assignment_id}`}
                        {successBanner.schedule_status &&
                          ` • Status: ${successBanner.schedule_status}`}
                      </>
                    )}
                  </p>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setSuccessBanner(null)}
                aria-label="Dismiss success notification"
                className="inline-flex h-7 w-7 shrink-0 cursor-pointer items-center justify-center rounded-md text-emerald-700 transition hover:bg-emerald-100"
              >
                <X className="h-4 w-4" />
              </button>
            </section>
          )}

          <section
            className={`space-y-3.5 rounded-2xl border p-4 text-sm shadow-xs sm:p-5 ${
              rosterData.roster_status === 'Draft'
                ? 'border-blue-200 bg-gradient-to-r from-blue-50/90 to-sky-50/70 text-blue-950'
                : 'border-slate-200/90 bg-slate-50/90 text-slate-700'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex items-start gap-2.5 sm:items-center">
                {rosterData.roster_status === 'Draft' ? (
                  <CheckCircle2 className="mt-0.5 h-4.5 w-4.5 shrink-0 text-blue-600 sm:mt-0" />
                ) : (
                  <Lock className="mt-0.5 h-4.5 w-4.5 shrink-0 text-slate-600 sm:mt-0" />
                )}
                <p className="text-xs leading-relaxed font-medium sm:text-sm">
                  {rosterData.roster_status === 'Draft' ? (
                    <>
                      <strong className="text-blue-900">Draft Roster:</strong>{' '}
                      This roster is editable. Use Auto-Generate, Add Entry,
                      Edit / Delete row actions, or Publish when ready.
                    </>
                  ) : (
                    <>
                      <strong>
                        {rosterData.roster_status} Roster (Read-Only):
                      </strong>{' '}
                      Entries in {rosterData.roster_status} rosters are locked
                      and cannot be created, edited, or deleted.
                    </>
                  )}
                </p>
              </div>

              {loading && (
                <span className="inline-flex shrink-0 items-center gap-1.5 rounded-full border border-blue-200 bg-white px-3 py-1 text-xs font-semibold text-blue-600">
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Refreshing...
                </span>
              )}
            </div>

            {(() => {
              const hasWorkflowActions =
                rosterData.roster_status === 'Draft' ||
                rosterData.roster_status === 'Pending Pod Approval' ||
                rosterData.roster_status === 'Pending Ops Approval' ||
                rosterData.roster_status === 'Approved' ||
                rosterData.roster_status === 'Published';

              return (
                <div
                  className={`grid grid-cols-1 gap-3 border-t pt-3.5 lg:grid-cols-12 ${
                    rosterData.roster_status === 'Draft'
                      ? 'border-blue-200/70'
                      : 'border-slate-200'
                  }`}
                >
                  {hasWorkflowActions ? (
                    <div className="rounded-xl border border-slate-200/90 bg-white/85 p-3 lg:col-span-5">
                      <p className="mb-2 text-[10px] font-bold tracking-wider text-slate-500 uppercase">
                        Schedule &amp; Workflow
                      </p>
                      <div className="flex flex-wrap items-center gap-1.5">
                        {rosterData.roster_status === 'Draft' && (
                          <>
                            {rosterData.total_count === 0 && (
                              <button
                                type="button"
                                onClick={() => setIsPreviewModalOpen(true)}
                                disabled={loading}
                                className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-sky-200 bg-sky-50/70 px-3 text-xs font-semibold text-sky-800 transition hover:bg-sky-100 disabled:cursor-not-allowed disabled:opacity-60"
                              >
                                <Sparkles className="h-3.5 w-3.5 text-sky-600" />
                                <span>Auto-Generate</span>
                              </button>
                            )}

                            <button
                              type="button"
                              onClick={handleOpenAddModal}
                              disabled={loading}
                              className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 text-xs font-semibold text-white shadow-2xs transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <Plus className="h-3.5 w-3.5" />
                              <span>Add Entry</span>
                            </button>

                            <Link
                              to={`/roster-validation?roster_id=${rosterData.roster_id}`}
                              className="inline-flex h-8.5 items-center gap-1.5 whitespace-nowrap rounded-lg border border-indigo-200 bg-white px-2.5 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-50"
                            >
                              <ShieldCheck className="h-3.5 w-3.5 text-indigo-600" />
                              <span>Validate</span>
                            </Link>

                            <button
                              type="button"
                              onClick={() => setApprovalModalAction('submit')}
                              disabled={loading}
                              className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-sky-300 bg-sky-50 px-2.5 text-xs font-semibold text-sky-800 transition hover:bg-sky-100 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <Send className="h-3.5 w-3.5 text-sky-600" />
                              <span>Submit Approval</span>
                            </button>

                            <button
                              type="button"
                              onClick={() =>
                                setTransitionTargetStatus('Published')
                              }
                              disabled={loading}
                              className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-emerald-300 bg-emerald-50 px-3 text-xs font-semibold text-emerald-800 transition hover:bg-emerald-100 disabled:cursor-not-allowed disabled:opacity-60"
                            >
                              <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                              <span>Publish Roster</span>
                            </button>
                          </>
                        )}

                        {rosterData.roster_status === 'Pending Pod Approval' && (
                          <button
                            type="button"
                            onClick={() => setApprovalModalAction('pod')}
                            disabled={loading}
                            className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-gradient-to-r from-sky-600 to-blue-600 px-3 text-xs font-semibold text-white shadow-2xs transition hover:from-sky-700 hover:to-blue-700 disabled:opacity-60"
                          >
                            <ClipboardCheck className="h-3.5 w-3.5" />
                            <span>Pod Lead Review</span>
                          </button>
                        )}

                        {rosterData.roster_status === 'Pending Ops Approval' && (
                          <button
                            type="button"
                            onClick={() => setApprovalModalAction('ops')}
                            disabled={loading}
                            className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-gradient-to-r from-indigo-600 to-blue-600 px-3 text-xs font-semibold text-white shadow-2xs transition hover:from-indigo-700 hover:to-blue-700 disabled:opacity-60"
                          >
                            <ClipboardCheck className="h-3.5 w-3.5" />
                            <span>Ops Manager Review</span>
                          </button>
                        )}

                        {rosterData.roster_status === 'Approved' && (
                          <button
                            type="button"
                            onClick={() =>
                              setTransitionTargetStatus('Published')
                            }
                            disabled={loading}
                            className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-emerald-300 bg-emerald-50 px-3 text-xs font-semibold text-emerald-800 transition hover:bg-emerald-100 disabled:opacity-60"
                          >
                            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                            <span>Publish Approved Roster</span>
                          </button>
                        )}

                        {rosterData.roster_status === 'Published' && (
                          <button
                            type="button"
                            onClick={() =>
                              setTransitionTargetStatus('Finalised')
                            }
                            disabled={loading}
                            className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg bg-gradient-to-r from-blue-600 to-indigo-600 px-3 text-xs font-semibold text-white transition hover:from-blue-700 hover:to-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
                          >
                            <Lock className="h-3.5 w-3.5" />
                            <span>Finalise Roster</span>
                          </button>
                        )}
                      </div>
                    </div>
                  ) : null}

                  {/* 2. AI & Planning Tools */}
                  <div
                    className={`rounded-xl border border-slate-200/90 bg-white/85 p-3 ${
                      hasWorkflowActions ? 'lg:col-span-4' : 'lg:col-span-7'
                    }`}
                  >
                    <p className="mb-2 text-[10px] font-bold tracking-wider text-slate-500 uppercase">
                      AI &amp; Planning Tools
                    </p>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => setIsAiAnalysisOpen(true)}
                        disabled={loading}
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 text-xs font-semibold text-indigo-800 transition hover:bg-indigo-100 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
                        <span>AI Analysis</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setIsBackupModalOpen(true)}
                        disabled={loading}
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-blue-200 bg-white px-2.5 text-xs font-semibold text-blue-700 transition hover:bg-blue-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <UserCheck className="h-3.5 w-3.5 text-blue-600" />
                        <span>Find Backups</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setIsCompareModalOpen(true)}
                        disabled={loading}
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-indigo-200 bg-white px-2.5 text-xs font-semibold text-indigo-700 transition hover:bg-indigo-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <ArrowLeftRight className="h-3.5 w-3.5 text-indigo-600" />
                        <span>Compare Plans</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setIsEquityModalOpen(true)}
                        disabled={loading}
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-cyan-200 bg-white px-2.5 text-xs font-semibold text-cyan-800 transition hover:bg-cyan-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        <Scale className="h-3.5 w-3.5 text-cyan-600" />
                        <span>Equity Report</span>
                      </button>

                      <Link
                        to={`/audit-history?roster_id=${rosterData.roster_id}`}
                        className="inline-flex h-8.5 items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-700 transition hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700"
                      >
                        <History className="h-3.5 w-3.5 text-slate-500" />
                        <span>Audit Log</span>
                      </Link>
                    </div>
                  </div>

                  {/* 3. Export & Share */}
                  <div
                    className={`rounded-xl border border-slate-200/90 bg-white/85 p-3 ${
                      hasWorkflowActions ? 'lg:col-span-3' : 'lg:col-span-5'
                    }`}
                  >
                    <p className="mb-2 text-[10px] font-bold tracking-wider text-slate-500 uppercase">
                      Export &amp; Share
                    </p>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => handleExportRoster('csv')}
                        disabled={loading || Boolean(exportBusyFormat)}
                        title="Download CSV (also compatible with Google Sheets File -> Import)"
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-700 transition hover:border-sky-300 hover:bg-sky-50 hover:text-sky-800 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {exportBusyFormat === 'csv' ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-sky-600" />
                        ) : (
                          <Download className="h-3.5 w-3.5 text-sky-600" />
                        )}
                        <span>CSV</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => handleExportRoster('xlsx')}
                        disabled={loading || Boolean(exportBusyFormat)}
                        title="Download multi-sheet Excel (.xlsx) workbook with Entries, Process Summary, and Daily Coverage"
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-emerald-200 bg-white px-2.5 text-xs font-semibold text-emerald-700 transition hover:bg-emerald-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {exportBusyFormat === 'xlsx' ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-emerald-600" />
                        ) : (
                          <FileSpreadsheet className="h-3.5 w-3.5 text-emerald-600" />
                        )}
                        <span>Excel (.xlsx)</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => handleExportRoster('tsv')}
                        disabled={loading || Boolean(exportBusyFormat)}
                        title="Copy tab-separated rows for instant paste into Google Sheets"
                        className="inline-flex h-8.5 cursor-pointer items-center gap-1.5 whitespace-nowrap rounded-lg border border-teal-200 bg-white px-2.5 text-xs font-semibold text-teal-700 transition hover:bg-teal-50 disabled:cursor-not-allowed disabled:opacity-60"
                      >
                        {exportBusyFormat === 'tsv' ? (
                          <Loader2 className="h-3.5 w-3.5 animate-spin text-teal-600" />
                        ) : (
                          <Copy className="h-3.5 w-3.5 text-teal-600" />
                        )}
                        <span>Copy Sheets</span>
                      </button>
                    </div>
                  </div>
                </div>
              );
            })()}
          </section>

          <RosterEntriesTable
            entries={rosterData.entries}
            rosterStatus={rosterData.roster_status}
            hasActiveFilters={hasCommittedActiveFilters}
            onClearFilters={handleClearFilters}
            onEditEntry={handleOpenEditModal}
            onDeleteEntry={handleOpenDeleteModal}
            onAmendEntry={(entry) => {
              setSuccessBanner(null);
              setAmendingEntry(entry);
            }}
          />

          <RosterPagination
            page={rosterData.page}
            totalPages={rosterData.total_pages}
            totalCount={rosterData.total_count}
            hasPrevious={rosterData.has_previous}
            hasNext={rosterData.has_next}
            loading={loading}
            onPageChange={handlePageChange}
          />
        </>
      )}

      {isPreviewModalOpen && rosterData && rosterData.roster_status === 'Draft' && (
        <MonthlyPreviewModal
          key={`${rosterData.roster_id}-${previewStrategyOverride ? `${previewStrategyOverride.weeklyOffMode}-${previewStrategyOverride.usePreferences}` : 'default'}`}
          roster={rosterData}
          initialStrategy={previewStrategyOverride}
          onClose={() => {
            setIsPreviewModalOpen(false);
            setPreviewStrategyOverride(null);
          }}
          onGenerated={(result) => {
            setPreviewStrategyOverride(null);
            handleRosterGenerated(result);
          }}
        />
      )}

      {isBackupModalOpen && rosterData && (
        <BackupRecommendationsModal
          roster={rosterData}
          initialDate={committedQuery?.roster_date || ''}
          initialProcessId={committedQuery?.process_id || ''}
          onAssigned={(createdEntry) => {
            setIsBackupModalOpen(false);
            handleEntryCreated(createdEntry);
          }}
          onClose={() => setIsBackupModalOpen(false)}
        />
      )}

      {isEquityModalOpen && rosterData && (
        <WeeklyOffEquityModal
          roster={rosterData}
          onClose={() => setIsEquityModalOpen(false)}
        />
      )}

      {isAiAnalysisOpen && rosterData && (
        <RosterAiAnalysisModal
          roster={rosterData}
          onClose={() => setIsAiAnalysisOpen(false)}
        />
      )}

      {isCompareModalOpen && (
        <PlanComparisonModal
          rosters={availableRosters}
          currentRosterId={rosterData?.roster_id ?? null}
          canApplyStrategy={Boolean(
            rosterData &&
              rosterData.roster_status === 'Draft' &&
              rosterData.total_count === 0
          )}
          onSelectStrategy={handleApplyComparedStrategy}
          onClose={() => setIsCompareModalOpen(false)}
        />
      )}

      {approvalModalAction && rosterData && (
        <RosterApprovalModal
          roster={rosterData}
          actionType={approvalModalAction}
          onClose={() => setApprovalModalAction(null)}
          onSuccess={(updated) => {
            setApprovalModalAction(null);
            handleStatusTransitionSuccess(updated);
          }}
        />
      )}

      {amendingEntry && rosterData && rosterData.roster_status === 'Published' && (
        <AmendPublishedEntryModal
          roster={rosterData}
          entry={amendingEntry}
          onClose={() => setAmendingEntry(null)}
          onSuccess={(amended) => {
            setAmendingEntry(null);
            setSuccessBanner({
              type: 'entry',
              message: amended.message || 'Published entry amended and notification logged.',
              entry_id: amended.entry_id,
              roster_date: amended.roster_date,
              employee_id: amended.employee_id,
              assignment_id: amended.assignment_id,
              schedule_status: amended.schedule_status,
            });
            handleRefresh();
          }}
        />
      )}

      {isCreateRosterOpen && (
        <CreateDraftRosterModal
          defaultMonth={filterMonth ? Number(filterMonth) : 1}
          defaultYear={yearFilterCheck.value ? String(yearFilterCheck.value) : '2027'}
          onClose={() => setIsCreateRosterOpen(false)}
          onSuccess={handleRosterCreated}
        />
      )}

      {transitionTargetStatus && rosterData && (
        <RosterStatusTransitionDialog
          roster={rosterData}
          targetStatus={transitionTargetStatus}
          onClose={() => setTransitionTargetStatus(null)}
          onSuccess={handleStatusTransitionSuccess}
        />
      )}

      {isAddModalOpen && rosterData && rosterData.roster_status === 'Draft' && (
        <AddRosterEntryModal
          roster={rosterData}
          initialDate={committedQuery?.roster_date || ''}
          onClose={() => setIsAddModalOpen(false)}
          onSuccess={handleEntryCreated}
        />
      )}

      {editingEntry && rosterData && rosterData.roster_status === 'Draft' && (
        <EditRosterEntryModal
          key={editingEntry.entry_id}
          roster={rosterData}
          entry={editingEntry}
          onClose={() => setEditingEntry(null)}
          onSuccess={handleEntryUpdated}
        />
      )}

      {deletingEntry && rosterData && rosterData.roster_status === 'Draft' && (
        <DeleteRosterEntryDialog
          key={deletingEntry.entry_id}
          roster={rosterData}
          entry={deletingEntry}
          onClose={() => setDeletingEntry(null)}
          onSuccess={handleEntryDeleted}
        />
      )}
    </div>
  );
}

export default RosterManagementPage;
