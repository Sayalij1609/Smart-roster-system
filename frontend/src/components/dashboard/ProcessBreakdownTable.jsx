function ProcessBreakdownTable({ processBreakdown }) {
  const rows = Array.isArray(processBreakdown) ? processBreakdown : [];

  return (
    <section
      aria-label="Process-level staffing breakdown"
      className="overflow-hidden rounded-xl border border-slate-200 bg-white"
    >
      <div className="border-b border-slate-200 bg-gradient-to-r from-white to-blue-50/35 px-5 py-4">
        <h3 className="text-base font-bold text-slate-900">
          Process-Level Staffing Breakdown
        </h3>
        <p className="mt-0.5 text-xs text-slate-600">
          Aggregated required staff, saved Working assignments, and staffing
          shortages across operational days in this roster month.
        </p>
      </div>

      {rows.length === 0 ? (
        <div className="px-5 py-8 text-center text-sm text-slate-500">
          No operational processes were scheduled in this roster month.
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50/90">
              <tr>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Process
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Brand ID
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Operational Days
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Fully Staffed Days
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Required Staff
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Assigned Staff
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Shortage
                </th>
                <th className="px-4 py-3 text-xs font-semibold text-slate-600 uppercase">
                  Status
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 bg-white">
              {rows.map((proc) => {
                const isFullyStaffed = Boolean(proc.is_fully_staffed);
                return (
                  <tr key={proc.process_id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <div className="font-semibold text-slate-900">
                        {proc.process_name}
                      </div>
                      <div className="font-mono text-xs text-blue-600 tabular-nums">
                        {proc.process_code} (#{proc.process_id})
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-indigo-700 tabular-nums">
                      #{proc.brand_id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700 tabular-nums">
                      {proc.operational_days}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-slate-700 tabular-nums">
                      {proc.fully_staffed_days} / {proc.operational_days}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-medium text-sky-700 tabular-nums">
                      {proc.required_staff}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-medium text-teal-700 tabular-nums">
                      {proc.assigned_staff}
                    </td>
                    <td
                      className={`whitespace-nowrap px-4 py-3 font-semibold tabular-nums ${
                        Number(proc.shortage ?? 0) > 0
                          ? 'text-rose-600'
                          : 'text-emerald-700'
                      }`}
                    >
                      {proc.shortage}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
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
