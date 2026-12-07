function ProcessBreakdownTable({ processBreakdown }) {
  const rows = Array.isArray(processBreakdown) ? processBreakdown : [];

  return (
    <section
      aria-label="Process-level staffing breakdown"
      className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-xs"
    >
      <div className="flex flex-col gap-2 border-b border-slate-200 bg-gradient-to-r from-white to-blue-50/35 px-5 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        <div>
          <h3 className="text-base font-bold text-slate-900">
            Process-Level Staffing Breakdown
          </h3>
          <p className="mt-0.5 text-xs text-slate-600">
            Aggregated required staff, saved Working assignments, and staffing
            shortages across operational days in this roster month.
          </p>
        </div>
        {rows.length > 0 ? (
          <span className="inline-flex shrink-0 items-center rounded-full border border-blue-200 bg-blue-50 px-3 py-1 text-xs font-semibold text-blue-700 tabular-nums">
            {rows.length} {rows.length === 1 ? 'Process' : 'Processes'}
          </span>
        ) : null}
      </div>

      {rows.length === 0 ? (
        <div className="px-6 py-10 text-center text-sm text-slate-500">
          No operational processes were scheduled in this roster month.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50/90">
              <tr>
                <th className="px-5 py-3.5 text-xs font-semibold text-slate-600 uppercase">
                  Process
                </th>
                <th className="whitespace-nowrap px-4 py-3.5 text-xs font-semibold text-slate-600 uppercase">
                  Brand ID
                </th>
                <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                  Operational Days
                </th>
                <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                  Fully Staffed Days
                </th>
                <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                  Required Staff
                </th>
                <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                  Assigned Staff
                </th>
                <th className="whitespace-nowrap px-4 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                  Shortage
                </th>
                <th className="whitespace-nowrap px-5 py-3.5 text-right text-xs font-semibold text-slate-600 uppercase">
                  Status
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {rows.map((proc) => {
                const isFullyStaffed = Boolean(proc.is_fully_staffed);
                return (
                  <tr key={proc.process_id} className="hover:bg-slate-50/70">
                    <td className="px-5 py-3.5">
                      <div className="font-semibold text-slate-900">
                        {proc.process_name}
                      </div>
                      <div className="font-mono text-xs text-blue-600 tabular-nums">
                        {proc.process_code} (#{proc.process_id})
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 font-mono text-xs text-indigo-700 tabular-nums">
                      #{proc.brand_id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right text-slate-700 tabular-nums">
                      {proc.operational_days}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right text-slate-700 tabular-nums">
                      {proc.fully_staffed_days} / {proc.operational_days}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right font-medium text-sky-700 tabular-nums">
                      {proc.required_staff}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3.5 text-right font-medium text-teal-700 tabular-nums">
                      {proc.assigned_staff}
                    </td>
                    <td
                      className={`whitespace-nowrap px-4 py-3.5 text-right font-semibold tabular-nums ${
                        Number(proc.shortage ?? 0) > 0
                          ? 'text-rose-600'
                          : 'text-emerald-700'
                      }`}
                    >
                      {proc.shortage}
                    </td>
                    <td className="whitespace-nowrap px-5 py-3.5 text-right">
                      {isFullyStaffed ? (
                        <span className="inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                          Fully Staffed
                        </span>
                      ) : (
                        <span className="inline-flex rounded-full border border-rose-200 bg-rose-50 px-2.5 py-0.5 text-xs font-semibold text-rose-700">
                          Shortage
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export default ProcessBreakdownTable;
