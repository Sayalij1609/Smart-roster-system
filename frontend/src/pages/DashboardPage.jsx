import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Info } from 'lucide-react';
import { Link } from 'react-router-dom';
import DailyStaffingTable from '../components/dashboard/DailyStaffingTable';
import DashboardControls from '../components/dashboard/DashboardControls';
import DashboardStateBanner from '../components/dashboard/DashboardStateBanner';
import DashboardSummaryCards from '../components/dashboard/DashboardSummaryCards';
import ProcessBreakdownTable from '../components/dashboard/ProcessBreakdownTable';
import RosterAiAnalysisModal from '../components/roster/RosterAiAnalysisModal';
import {
  getRosterSummary,
  listRosters,
  parseRosterApiError,
} from '../services/rosterService';

function DashboardPage() {
  const [refreshTick, setRefreshTick] = useState(0);
  const [selectedRosterId, setSelectedRosterId] = useState(null);
  const [aiAnalysisOpen, setAiAnalysisOpen] = useState(false);

  const [rostersResult, setRostersResult] = useState({
    listKey: null,
    rosters: [],
    errorInfo: null,
  });

  const [summaryResult, setSummaryResult] = useState({
    summaryKey: null,
    summary: null,
    errorInfo: null,
  });

  const listRequestIdRef = useRef(0);
  const summaryRequestIdRef = useRef(0);

  const listKey = String(refreshTick);
  const loadingRosters = rostersResult.listKey !== listKey;
  const availableRosters = rostersResult.rosters;
  const rostersError =
    rostersResult.listKey === listKey ? rostersResult.errorInfo : null;

  const effectiveRosterId =
    availableRosters.find((item) => item.roster_id === selectedRosterId)
      ?.roster_id ??
    availableRosters[0]?.roster_id ??
    null;

  const selectedRosterMeta =
    availableRosters.find((item) => item.roster_id === effectiveRosterId) ??
    null;

  const summaryKey =
    effectiveRosterId !== null ? `${effectiveRosterId}-${refreshTick}` : null;
  const loadingSummary = Boolean(
    summaryKey && summaryResult.summaryKey !== summaryKey
  );
  const summary =
    summaryKey && summaryResult.summaryKey === summaryKey
      ? summaryResult.summary
      : null;
  const summaryError =
    summaryKey && summaryResult.summaryKey === summaryKey
      ? summaryResult.errorInfo
      : null;

  useEffect(() => {
    const controller = new AbortController();
    const currentReqId = listRequestIdRef.current + 1;
    listRequestIdRef.current = currentReqId;

    listRosters({ page: 1, page_size: 200 }, { signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted || listRequestIdRef.current !== currentReqId) {
          return;
        }
        setRostersResult({
          listKey,
          rosters: data.rosters || [],
          errorInfo: null,
        });
      })
      .catch((error) => {
        if (controller.signal.aborted || listRequestIdRef.current !== currentReqId) {
          return;
        }
        const parsed = parseRosterApiError(error);
        if (parsed.isCanceled) {
          return;
        }
        setRostersResult({
          listKey,
          rosters: [],
          errorInfo: parsed,
        });
      });

    return () => {
      controller.abort();
    };
  }, [listKey]);

  useEffect(() => {
    if (!effectiveRosterId || !summaryKey) {
      summaryRequestIdRef.current += 1;
      return undefined;
    }

    const controller = new AbortController();
    const currentReqId = summaryRequestIdRef.current + 1;
    summaryRequestIdRef.current = currentReqId;

    getRosterSummary(effectiveRosterId, { signal: controller.signal })
      .then((data) => {
        if (
          controller.signal.aborted ||
          summaryRequestIdRef.current !== currentReqId
        ) {
          return;
        }
        setSummaryResult({
          summaryKey,
          summary: data,
          errorInfo: null,
        });
      })
      .catch((error) => {
        if (
          controller.signal.aborted ||
          summaryRequestIdRef.current !== currentReqId
        ) {
          return;
        }
        const parsed = parseRosterApiError(error);
        if (parsed.isCanceled) {
          return;
        }
        setSummaryResult({
          summaryKey,
          summary: null,
          errorInfo: parsed,
        });
      });

    return () => {
      controller.abort();
    };
  }, [effectiveRosterId, summaryKey]);

  const handleRefresh = () => {
    setRefreshTick((prev) => prev + 1);
  };

  const combinedLoading = loadingRosters || loadingSummary;
  const combinedError = rostersError || summaryError;
  const emptyNoRosters =
    !combinedLoading && !combinedError && availableRosters.length === 0;

  return (
    <div className="space-y-6">
      <DashboardControls
        rosters={availableRosters}
        loadingRosters={loadingRosters}
        selectedRosterId={effectiveRosterId}
        selectedRosterMeta={selectedRosterMeta}
        onRosterSelect={setSelectedRosterId}
        onRefresh={handleRefresh}
        onOpenAiAnalysis={() => setAiAnalysisOpen(true)}
        loading={combinedLoading}
      />

      <DashboardStateBanner
        loading={combinedLoading && !summary}
        emptyNoRosters={emptyNoRosters}
        errorInfo={combinedError}
        onRetry={handleRefresh}
      />

      {summary && !combinedError && (
        <>
          <DashboardSummaryCards summary={summary} />

          {Number(summary.total_entries ?? 0) === 0 && (
            <section className="flex flex-col gap-3 rounded-2xl border border-blue-200 bg-gradient-to-r from-white to-sky-50/50 px-5 py-4 text-sm text-slate-700 shadow-xs sm:flex-row sm:items-center sm:justify-between sm:px-6">
              <div className="flex items-start gap-3">
                <Info
                  className="mt-0.5 h-4.5 w-4.5 shrink-0 text-blue-600"
                  aria-hidden="true"
                />
                <p className="leading-relaxed">
                  Roster #{summary.roster_id} ({summary.roster_status}) currently
                  contains <strong>0 saved entries</strong> in{' '}
                  <code className="font-mono text-xs text-blue-800">roster_entries</code>. Assigned
                  staff counts reflect actual saved entries (0) until shifts are
                  added in Roster Management.
                </p>
              </div>
              <Link
                to={`/roster-management?roster_id=${summary.roster_id}`}
                className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl border border-blue-200 bg-blue-50 px-3.5 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-100"
              >
                <span>Open Roster Management</span>
                <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
              </Link>
            </section>
          )}

          {Number(summary.total_operational_days ?? 0) === 0 && (
            <section className="flex items-start gap-3 rounded-2xl border border-amber-200 bg-amber-50/40 px-5 py-4 text-sm text-slate-700 shadow-xs sm:px-6">
              <Info
                className="mt-0.5 h-4.5 w-4.5 shrink-0 text-amber-600"
                aria-hidden="true"
              />
              <p className="leading-relaxed">
                No operational processes are scheduled for this month in active
                process rules, so required and assigned counts are zero.
              </p>
            </section>
          )}

          <ProcessBreakdownTable processBreakdown={summary.process_breakdown} />

          <DailyStaffingTable
            key={`${summary.roster_id}-${summary.month}-${summary.year}-${summary.total_entries}`}
            dailyRosters={summary.daily_rosters}
          />
        </>
      )}

      {aiAnalysisOpen && selectedRosterMeta ? (
        <RosterAiAnalysisModal
          roster={selectedRosterMeta}
          onClose={() => setAiAnalysisOpen(false)}
        />
      ) : null}
    </div>
  );
}

export default DashboardPage;
