import { useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  Clock,
  Info,
  Loader2,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import RosterValidationTargetBar from '../components/validation/RosterValidationTargetBar';
import ValidationConfirmDialog from '../components/validation/ValidationConfirmDialog';
import ValidationResultPanel from '../components/validation/ValidationResultPanel';
import ValidationTriggerPanel from '../components/validation/ValidationTriggerPanel';
import { useMasterListQuery } from '../hooks/useMasterListQuery';
import {
  getAiStatus,
  getRosterEntries,
  listRosters,
  parseRosterApiError,
  validateDailyRoster,
  validateMonthlyRoster,
} from '../services/rosterService';
import {
  formatRosterMonthName,
  parsePositiveInt,
  validateDateInRosterPeriod,
} from '../utils/rosterUtils';

const VALIDATION_FALLBACKS = {
  400: 'Validation failed checks. Ensure the roster is in Draft status and the selected date matches the roster period.',
  404: 'Target roster was not found.',
  422: 'Validation parameters failed request validation.',
  500: 'Server error while executing roster validation.',
};

function resolveInitialValidationRosterId(propRosterId) {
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

function RosterValidationPage({ initialRosterId = null }) {
  const [resolvedInitialId] = useState(() =>
    resolveInitialValidationRosterId(initialRosterId)
  );
  const [rosterIdInput, setRosterIdInput] = useState(() =>
    resolvedInitialId ? String(resolvedInitialId) : ''
  );
  const [selectorError, setSelectorError] = useState(null);

  const [committedTarget, setCommittedTarget] = useState(() =>
    resolvedInitialId
      ? { roster_id: resolvedInitialId, refreshNonce: 1 }
      : null
  );
  const rostersQuery = useMasterListQuery(listRosters, {
    page: 1,
    page_size: 200,
  });
  const [fetchResult, setFetchResult] = useState({
    queryKey: null,
    data: null,
    errorInfo: null,
  });

  const [dailyDate, setDailyDate] = useState('');
  const [validatedBy, setValidatedBy] = useState('');
  const [triggerError, setTriggerError] = useState(null);
  const [apiValidationError, setApiValidationError] = useState(null);

  const [pendingConfirm, setPendingConfirm] = useState(null);
  const [validating, setValidating] = useState(false);
  const [sessionRuns, setSessionRuns] = useState([]);
  const [selectedRunId, setSelectedRunId] = useState(null);
  const [aiStatus, setAiStatus] = useState(null);

  const lookupRequestIdRef = useRef(0);
  const isValidatingRef = useRef(false);
  const validateControllerRef = useRef(null);

  useEffect(() => {
    let ignore = false;
    const controller = new AbortController();
    getAiStatus({ signal: controller.signal })
      .then((res) => {
        if (!ignore) {
          setAiStatus(res);
        }
      })
      .catch(() => {
        // Non-critical diagnostic indicator; keep UI usable if status fetch fails
      });
    return () => {
      ignore = true;
      controller.abort();
    };
  }, []);

  const queryKey = committedTarget ? JSON.stringify(committedTarget) : null;
  const loadingTarget = Boolean(queryKey && fetchResult.queryKey !== queryKey);

  useEffect(() => {
    if (!committedTarget || !queryKey) {
      return undefined;
    }

    const controller = new AbortController();
    const requestId = lookupRequestIdRef.current + 1;
    lookupRequestIdRef.current = requestId;

    getRosterEntries(
      {
        roster_id: committedTarget.roster_id,
        page: 1,
        page_size: 1,
      },
      { signal: controller.signal }
    )
      .then((data) => {
        if (
          controller.signal.aborted ||
          lookupRequestIdRef.current !== requestId
        ) {
          return;
        }
        setFetchResult({
          queryKey,
          data,
          errorInfo: null,
        });
      })
      .catch((error) => {
        if (
          controller.signal.aborted ||
          lookupRequestIdRef.current !== requestId
        ) {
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
  }, [committedTarget, queryKey]);

  useEffect(() => {
    return () => {
      if (validateControllerRef.current) {
        validateControllerRef.current.abort();
      }
    };
  }, []);

  const currentMatch =
    queryKey && fetchResult.queryKey === queryKey ? fetchResult : null;

  const sameRosterPreviousData =
    loadingTarget &&
    committedTarget &&
    fetchResult.data &&
    fetchResult.data.roster_id === committedTarget.roster_id
      ? fetchResult.data
      : null;

  const rosterData = currentMatch?.data ?? sameRosterPreviousData;
  const lookupErrorInfo = currentMatch?.errorInfo ?? null;

  const activeResult =
    sessionRuns.find((run) => run.validation_id === selectedRunId) ||
    sessionRuns[0] ||
    null;

  const handleSubmitRoster = () => {
    if (validating) {
      return;
    }
    const trimmed = String(rosterIdInput).trim();
    if (!trimmed) {
      setSelectorError('Please enter a numeric Roster ID.');
      return;
    }

    const parsed = parsePositiveInt(trimmed, 'Roster ID', { required: true });
    if (parsed.error || !parsed.value) {
      setSelectorError(parsed.error);
      return;
    }

    setSelectorError(null);
    setTriggerError(null);
    setApiValidationError(null);
    setPendingConfirm(null);
    setDailyDate('');
    setCommittedTarget((prev) => ({
      roster_id: parsed.value,
      refreshNonce: (prev?.refreshNonce ?? 0) + 1,
    }));
  };

  const handleSelectRosterFromList = (rawId) => {
    if (validating) {
      return;
    }
    if (!rawId) {
      handleClearRoster();
      return;
    }
    const parsed = Number(rawId);
    if (!Number.isInteger(parsed) || parsed <= 0) {
      return;
    }
    setRosterIdInput(String(parsed));
    setSelectorError(null);
    setTriggerError(null);
    setApiValidationError(null);
    setPendingConfirm(null);
    setDailyDate('');
    setCommittedTarget((prev) => ({
      roster_id: parsed,
      refreshNonce: (prev?.refreshNonce ?? 0) + 1,
    }));
  };

  const handleClearRoster = () => {
    if (validating) {
      return;
    }
    lookupRequestIdRef.current += 1;
    setRosterIdInput('');
    setSelectorError(null);
    setTriggerError(null);
    setApiValidationError(null);
    setPendingConfirm(null);
    setDailyDate('');
    setCommittedTarget(null);
    setFetchResult({
      queryKey: null,
      data: null,
      errorInfo: null,
    });
  };

  const handleRefreshRoster = () => {
    if (!committedTarget || validating) {
      return;
    }
    setCommittedTarget((prev) =>
      prev ? { ...prev, refreshNonce: prev.refreshNonce + 1 } : null
    );
  };

  const validateActorField = () => {
    const trimmed = validatedBy.trim();
    if (trimmed.length > 100) {
      return {
        value: null,
        error: 'Validated By cannot exceed 100 characters.',
      };
    }
    return { value: trimmed || undefined, error: null };
  };

  const handleRequestDailyValidation = () => {
    if (!rosterData || rosterData.roster_status !== 'Draft' || validating) {
      return;
    }

    const dateCheck = validateDateInRosterPeriod(
      dailyDate,
      rosterData.month,
      rosterData.year
    );
    if (dateCheck.error || !dateCheck.value) {
      setTriggerError(dateCheck.error);
      setApiValidationError(null);
      return;
    }

    const actorCheck = validateActorField();
    if (actorCheck.error) {
      setTriggerError(actorCheck.error);
      setApiValidationError(null);
      return;
    }

    setTriggerError(null);
    setApiValidationError(null);
    setPendingConfirm({
      scope: 'DAILY',
      roster_id: rosterData.roster_id,
      roster_date: dateCheck.value,
      validated_by: actorCheck.value,
    });
  };

  const handleRequestMonthlyValidation = () => {
    if (!rosterData || rosterData.roster_status !== 'Draft' || validating) {
      return;
    }

    const actorCheck = validateActorField();
    if (actorCheck.error) {
      setTriggerError(actorCheck.error);
      setApiValidationError(null);
      return;
    }

    setTriggerError(null);
    setApiValidationError(null);
    setPendingConfirm({
      scope: 'MONTHLY',
      roster_id: rosterData.roster_id,
      validated_by: actorCheck.value,
    });
  };

  const handleConfirmValidation = async () => {
    if (!pendingConfirm || isValidatingRef.current || validating) {
      return;
    }

    isValidatingRef.current = true;
    setValidating(true);
    setApiValidationError(null);

    const controller = new AbortController();
    validateControllerRef.current = controller;

    try {
      const response =
        pendingConfirm.scope === 'DAILY'
          ? await validateDailyRoster(
              {
                roster_id: pendingConfirm.roster_id,
                roster_date: pendingConfirm.roster_date,
                validated_by: pendingConfirm.validated_by,
              },
              { signal: controller.signal }
            )
          : await validateMonthlyRoster(
              {
                roster_id: pendingConfirm.roster_id,
                validated_by: pendingConfirm.validated_by,
              },
              { signal: controller.signal }
            );

      if (controller.signal.aborted) {
        return;
      }

      isValidatingRef.current = false;
      setValidating(false);
      setPendingConfirm(null);
      setSessionRuns((prev) => [
        response,
        ...prev.filter((item) => item.validation_id !== response.validation_id),
      ]);
      setSelectedRunId(response.validation_id);
    } catch (error) {
      isValidatingRef.current = false;
      setValidating(false);
      setPendingConfirm(null);
      if (controller.signal.aborted) {
        return;
      }
      const parsed = parseRosterApiError(error, {
        fallbackMessages: VALIDATION_FALLBACKS,
      });
      if (parsed.isCanceled) {
        return;
      }
      setApiValidationError(parsed);
    }
  };

  return (
    <div className="space-y-6">
      {aiStatus ? (
        <div
          className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs ${
            aiStatus.ai_configured
              ? 'border-indigo-200 bg-gradient-to-r from-indigo-50/80 via-blue-50/70 to-sky-50/80 text-indigo-900'
              : 'border-slate-200 bg-slate-50/90 text-slate-700'
          }`}
        >
          <div className="flex items-center gap-2 font-medium">
            <Sparkles
              className={`h-4 w-4 shrink-0 ${
                aiStatus.ai_configured ? 'text-indigo-600' : 'text-slate-500'
              }`}
            />
            <span>
              {aiStatus.provider === 'groq'
                ? `Conflict Advisor AI: Groq (${aiStatus.model})`
                : aiStatus.provider === 'gemini'
                  ? `Conflict Advisor AI: Gemini (${aiStatus.model})`
                  : 'Conflict Advisor: Offline Rule Engine (configure GROQ_API_KEY in backend/.env to enable Groq narrative AI)'}
            </span>
          </div>
          <span
            className={`rounded-full border px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide ${
              aiStatus.ai_configured
                ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
                : 'border-slate-200 bg-white text-slate-600'
            }`}
          >
            {aiStatus.ai_configured ? `${aiStatus.provider} active` : 'rule_engine'}
          </span>
        </div>
      ) : null}

      <RosterValidationTargetBar
        rosters={rostersQuery.data?.rosters || []}
        loadingRosters={rostersQuery.loading}
        rosterIdInput={rosterIdInput}
        validationError={selectorError}
        loadedRoster={rosterData}
        hasCommittedRoster={Boolean(committedTarget)}
        loading={loadingTarget}
        disabled={validating}
        onRosterIdChange={(value) => {
          setSelectorError(null);
          setRosterIdInput(value);
        }}
        onSelectRosterFromList={handleSelectRosterFromList}
        onSubmitRoster={handleSubmitRoster}
        onClearRoster={handleClearRoster}
        onRefresh={handleRefreshRoster}
      />

      {!committedTarget && !loadingTarget && (
        <section className="rounded-2xl border border-slate-200 bg-gradient-to-b from-white to-sky-50/35 p-8 text-center shadow-xs">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full border border-blue-200 bg-blue-50 text-blue-600">
            <ShieldCheck className="h-6 w-6" />
          </div>
          <h3 className="mt-3 text-base font-bold text-slate-900">
            Select a Draft Roster to Validate
          </h3>
          <p className="mx-auto mt-1.5 max-w-lg text-sm text-slate-600">
            Choose an existing roster from the dropdown above or enter a numeric
            Roster ID to verify its status and run Daily or Monthly validation.
          </p>
        </section>
      )}

      {loadingTarget && !rosterData && (
        <section className="flex items-center justify-center gap-3 rounded-xl border border-slate-200 bg-white p-10 text-sm font-medium text-slate-600 shadow-xs">
          <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
          <span>Loading roster #{committedTarget?.roster_id} details...</span>
        </section>
      )}

      {lookupErrorInfo && (
        <section
          role="alert"
          className="flex flex-col gap-3 rounded-xl border border-rose-200 bg-rose-50 p-5 sm:flex-row sm:items-center sm:justify-between"
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
            <div>
              <h3 className="text-sm font-semibold text-rose-900">
                {lookupErrorInfo.status === 404
                  ? 'Roster Not Found'
                  : 'Unable to Load Roster'}
              </h3>
              <p className="mt-1 text-sm text-rose-800">
                {lookupErrorInfo.message}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRefreshRoster}
            className="inline-flex h-9 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-rose-300 bg-white px-3.5 text-xs font-semibold text-rose-700 transition hover:bg-rose-100"
          >
            Retry Request
          </button>
        </section>
      )}

      {rosterData && (
        <ValidationTriggerPanel
          roster={rosterData}
          dailyDate={dailyDate}
          validatedBy={validatedBy}
          triggerError={triggerError}
          validating={validating}
          onDailyDateChange={(value) => {
            setTriggerError(null);
            setApiValidationError(null);
            setDailyDate(value);
          }}
          onValidatedByChange={(value) => {
            setTriggerError(null);
            setValidatedBy(value);
          }}
          onRequestDailyValidation={handleRequestDailyValidation}
          onRequestMonthlyValidation={handleRequestMonthlyValidation}
        />
      )}

      {apiValidationError && (
        <section
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 p-5 text-sm text-rose-800"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
          <div>
            <h3 className="font-semibold text-rose-900">
              Validation Request Failed
              {apiValidationError.status
                ? ` (HTTP ${apiValidationError.status})`
                : ''}
            </h3>
            <p className="mt-1">{apiValidationError.message}</p>
          </div>
        </section>
      )}

      {/* Backend history limitation disclosure + in-session run switcher */}
      <section className="rounded-xl border border-slate-200 bg-white p-5 shadow-xs">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-center gap-2">
            <Clock className="h-4 w-4 text-blue-600" />
            <h3 className="text-sm font-bold text-slate-900">
              Validation Runs (Current Session)
            </h3>
          </div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-slate-50 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
            <Info className="h-3.5 w-3.5 text-slate-400" />
            <span>
              Historical runs from previous sessions are unavailable (no backend
              GET validation-history endpoint exists)
            </span>
          </span>
        </div>

        {sessionRuns.length === 0 ? (
          <p className="mt-2.5 text-xs text-slate-600">
            No validation runs have been triggered in this browser session yet.
            Load a Draft roster and run Daily or Monthly validation to inspect
            results here.
          </p>
        ) : (
          <div className="mt-3 flex flex-wrap gap-2">
            {sessionRuns.map((run) => {
              const isSelected =
                activeResult?.validation_id === run.validation_id;
              const targetLabel =
                run.validation_scope === 'DAILY'
                  ? run.validation_date
                  : `${formatRosterMonthName(run.month)} ${run.year}`;

              return (
                <button
                  key={run.validation_id}
                  type="button"
                  onClick={() => setSelectedRunId(run.validation_id)}
                  className={`inline-flex cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium transition tabular-nums ${
                    isSelected
                      ? 'border-blue-300 bg-blue-50 text-blue-900 shadow-2xs'
                      : 'border-slate-200 bg-white text-slate-700 hover:border-blue-200 hover:bg-blue-50/40'
                  }`}
                >
                  <span className="font-semibold">
                    #{run.validation_id} ({run.validation_scope})
                  </span>
                  <span>{targetLabel}</span>
                  <span className="rounded bg-white/80 px-1.5 py-0.5 text-[11px] font-semibold">
                    {run.validation_status}
                  </span>
                </button>
              );
            })}
          </div>
        )}
      </section>

      {activeResult && (
        <ValidationResultPanel
          key={activeResult.validation_id}
          result={activeResult}
        />
      )}

      {pendingConfirm && rosterData && (
        <ValidationConfirmDialog
          pendingAction={pendingConfirm}
          roster={rosterData}
          validating={validating}
          onCancel={() => !validating && setPendingConfirm(null)}
          onConfirm={handleConfirmValidation}
        />
      )}
    </div>
  );
}

export default RosterValidationPage;
