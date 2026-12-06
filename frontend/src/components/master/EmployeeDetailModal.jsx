import { useEffect, useState } from 'react';
import { AlertCircle, Briefcase, Loader2, Mail, Phone, User } from 'lucide-react';
import {
  getEmployee,
  listEmployeeAssignments,
  parseMasterApiError,
} from '../../services/masterDataService';
import MasterModalShell from './MasterModalShell';
import MasterStatusBadge from './MasterStatusBadge';

function EmployeeDetailModal({ employee, onClose }) {
  const employeeId = employee?.employee_id;
  const [state, setState] = useState({
    loadedId: null,
    detail: null,
    assignments: [],
    error: null,
  });

  useEffect(() => {
    if (!employeeId) {
      return undefined;
    }

    let ignore = false;
    const controller = new AbortController();

    Promise.all([
      getEmployee(employeeId, { signal: controller.signal }),
      listEmployeeAssignments(
        { employee_id: employeeId, page: 1, page_size: 100 },
        { signal: controller.signal }
      ),
    ])
      .then(([detailData, assignmentsData]) => {
        if (ignore) {
          return;
        }
        setState({
          loadedId: employeeId,
          detail: detailData,
          assignments: assignmentsData?.items || [],
          error: null,
        });
      })
      .catch((err) => {
        if (ignore) {
          return;
        }
        const parsed = parseMasterApiError(err);
        if (parsed.isCanceled) {
          return;
        }
        setState({
          loadedId: employeeId,
          detail: null,
          assignments: [],
          error: parsed.message,
        });
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [employeeId]);

  const loading = Boolean(employeeId) && state.loadedId !== employeeId;
  const profile = (!loading && state.detail) || employee;
  const assignments = !loading ? state.assignments : [];
  const error = !loading ? state.error : null;

  return (
    <MasterModalShell
      title={profile?.full_name || 'Employee Profile'}
      subtitle={
        profile?.employee_code
          ? `Employee Code: ${profile.employee_code}`
          : 'Employee details and process assignments'
      }
      icon={User}
      maxWidthClass="max-w-2xl"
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
      <div className="space-y-5">
        <div className="grid grid-cols-1 gap-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4 sm:grid-cols-2">
          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Status
            </p>
            <div className="mt-1">
              <MasterStatusBadge status={profile?.status} />
            </div>
          </div>

          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Pod
            </p>
            <p className="mt-1 text-sm font-medium text-slate-900">
              {profile?.pod_name || 'Unassigned'}
              {profile?.pod_name && profile?.pod_status !== 'Active' ? (
                <span className="ml-1.5 text-xs text-slate-500">
                  ({profile.pod_status})
                </span>
              ) : null}
            </p>
          </div>

          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Email
            </p>
            <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-700">
              <Mail className="h-3.5 w-3.5 text-slate-400" />
              <span>{profile?.email || 'Not provided'}</span>
            </p>
          </div>

          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Phone
            </p>
            <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-700">
              <Phone className="h-3.5 w-3.5 text-slate-400" />
              <span>{profile?.phone || 'Not provided'}</span>
            </p>
          </div>

          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Joining Date
            </p>
            <p className="mt-1 text-sm text-slate-700 tabular-nums">
              {profile?.joining_date || 'Not specified'}
            </p>
          </div>

          <div>
            <p className="text-xs font-medium tracking-wide text-slate-500 uppercase">
              Total Assignments
            </p>
            <p className="mt-1 text-sm font-semibold text-slate-900 tabular-nums">
              {profile?.assignment_count ?? 0}
            </p>
          </div>
        </div>

        <section>
          <div className="mb-2.5 flex items-center gap-2">
            <Briefcase className="h-4 w-4 text-blue-600" />
            <h3 className="text-sm font-bold text-slate-900">
              Brand & Process Assignments
            </h3>
          </div>

          {loading ? (
            <div className="flex items-center gap-2 rounded-xl border border-slate-200 px-4 py-6 text-sm text-slate-500">
              <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
              <span>Loading assignments...</span>
            </div>
          ) : error ? (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <span>{error}</span>
            </div>
          ) : assignments.length === 0 ? (
            <div className="rounded-xl border border-dashed border-slate-200 px-4 py-6 text-center text-sm text-slate-500">
              This employee does not have any process assignments yet.
            </div>
          ) : (
            <div className="overflow-x-auto rounded-xl border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 text-slate-600">
                  <tr>
                    <th className="px-3.5 py-2.5 font-semibold">Brand</th>
                    <th className="px-3.5 py-2.5 font-semibold">Process</th>
                    <th className="px-3.5 py-2.5 font-semibold">Start Date</th>
                    <th className="px-3.5 py-2.5 font-semibold">End Date</th>
                    <th className="px-3.5 py-2.5 font-semibold">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white text-slate-700">
                  {assignments.map((item) => (
                    <tr key={item.assignment_id}>
                      <td className="px-3.5 py-2.5 font-medium text-slate-900">
                        {item.brand_name || item.brand_code}
                      </td>
                      <td className="px-3.5 py-2.5">
                        {item.process_name || item.process_code}
                      </td>
                      <td className="px-3.5 py-2.5 tabular-nums">
                        {item.start_date}
                      </td>
                      <td className="px-3.5 py-2.5 tabular-nums">
                        {item.end_date || 'Ongoing'}
                      </td>
                      <td className="px-3.5 py-2.5">
                        <MasterStatusBadge status={item.status} />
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

export default EmployeeDetailModal;
