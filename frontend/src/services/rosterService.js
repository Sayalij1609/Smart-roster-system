import axios from 'axios';
import api from './api';

const PATCH_REQUIRED_FIELDS = [
  'employee_id',
  'assignment_id',
  'roster_date',
  'schedule_status',
];

const PATCH_NULLABLE_SHIFT_FIELDS = ['shift_start', 'shift_end'];

function cleanQueryParams(params = {}) {
  return Object.fromEntries(
    Object.entries(params).filter(
      ([, value]) => value !== undefined && value !== null && value !== ''
    )
  );
}

/**
 * Fetch read-only monthly roster allocation preview for an eligible empty Draft roster.
 */
export async function getMonthlyPreview(month, year, rosterId, options = {}) {
  const params = cleanQueryParams({
    month,
    year,
    roster_id: rosterId,
  });

  const response = await api.get('/api/roster/monthly-preview', {
    params,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Fetch paginated roster entries for an existing roster across all statuses.
 */
export async function getRosterEntries(params = {}, options = {}) {
  const cleanParams = cleanQueryParams(params);

  const response = await api.get('/api/roster/entries', {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Fetch eligible and excluded employees for a process on a given roster date.
 */
export async function getEligibleEmployees(params = {}, options = {}) {
  const cleanParams = cleanQueryParams(params);

  const response = await api.get('/api/roster/eligible-employees', {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Manually create a single roster entry on an existing Draft roster.
 */
export async function createRosterEntry(payload, options = {}) {
  const trimmedChangedBy =
    typeof payload.changed_by === 'string' ? payload.changed_by.trim() : '';

  const body = {
    roster_id: payload.roster_id,
    employee_id: payload.employee_id,
    assignment_id: payload.assignment_id,
    roster_date: payload.roster_date,
    schedule_status: payload.schedule_status,
    shift_start: payload.shift_start ? payload.shift_start : null,
    shift_end: payload.shift_end ? payload.shift_end : null,
    changed_by: trimmedChangedBy || null,
  };

  const response = await api.post('/api/roster/entries', body, {
    signal: options.signal,
  });
  return response.data;
}

/**
 * Partially update an existing Draft roster entry with changed fields only.
 */
export async function updateRosterEntry(entryId, payload = {}, options = {}) {
  const parsedEntryId = Number(entryId);
  if (!Number.isInteger(parsedEntryId) || parsedEntryId <= 0) {
    throw new Error('Entry ID must be a positive integer.');
  }

  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
    throw new Error('Update payload must be an object.');
  }

  const body = {};

  for (const field of PATCH_REQUIRED_FIELDS) {
    if (
      Object.prototype.hasOwnProperty.call(payload, field) &&
      payload[field] !== undefined
    ) {
      if (payload[field] === null || payload[field] === '') {
        throw new Error(
          `${field} cannot be null or empty in an update request.`
        );
      }
      body[field] = payload[field];
    }
  }

  for (const field of PATCH_NULLABLE_SHIFT_FIELDS) {
    if (
      Object.prototype.hasOwnProperty.call(payload, field) &&
      payload[field] !== undefined
    ) {
      body[field] =
        payload[field] === null || payload[field] === ''
          ? null
          : payload[field];
    }
  }

  const hasEntryFieldChange =
    PATCH_REQUIRED_FIELDS.some((field) =>
      Object.prototype.hasOwnProperty.call(body, field)
    ) ||
    PATCH_NULLABLE_SHIFT_FIELDS.some((field) =>
      Object.prototype.hasOwnProperty.call(body, field)
    );

  if (!hasEntryFieldChange) {
    throw new Error(
      'At least one roster entry field must be changed before updating.'
    );
  }

  if (
    Object.prototype.hasOwnProperty.call(payload, 'changed_by') &&
    typeof payload.changed_by === 'string' &&
    payload.changed_by.trim()
  ) {
    body.changed_by = payload.changed_by.trim();
  }

  const response = await api.patch(`/api/roster/entries/${parsedEntryId}`, body, {
    signal: options.signal,
  });
  return response.data;
}

/**
 * Delete an existing Draft roster entry with optional changed_by audit metadata.
 */
export async function deleteRosterEntry(entryId, params = {}, options = {}) {
  const parsedEntryId = Number(entryId);
  if (!Number.isInteger(parsedEntryId) || parsedEntryId <= 0) {
    throw new Error('Entry ID must be a positive integer.');
  }

  const rawChangedBy =
    typeof params === 'string' ? params : params?.changed_by;
  const trimmedChangedBy =
    typeof rawChangedBy === 'string' ? rawChangedBy.trim() : '';

  const cleanParams = cleanQueryParams({
    changed_by: trimmedChangedBy,
  });

  const response = await api.delete(`/api/roster/entries/${parsedEntryId}`, {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Trigger deliberate daily validation on a Draft roster date (query params).
 */
export async function validateDailyRoster(params = {}, options = {}) {
  const cleanParams = cleanQueryParams({
    roster_id: params.roster_id,
    roster_date: params.roster_date,
    validated_by:
      typeof params.validated_by === 'string' && params.validated_by.trim()
        ? params.validated_by.trim()
        : undefined,
  });

  const response = await api.post('/api/roster/validate-daily', null, {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Trigger deliberate monthly validation across an entire Draft roster month (query params).
 */
export async function validateMonthlyRoster(params = {}, options = {}) {
  const cleanParams = cleanQueryParams({
    roster_id: params.roster_id,
    validated_by:
      typeof params.validated_by === 'string' && params.validated_by.trim()
        ? params.validated_by.trim()
        : undefined,
  });

  const response = await api.post('/api/roster/validate-monthly', null, {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * List existing rosters with optional month, year, status filters and pagination.
 */
export async function listRosters(params = {}, options = {}) {
  const cleanParams = cleanQueryParams(params);

  const response = await api.get('/api/rosters', {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Create a new Draft roster for a calendar month and year.
 */
export async function createDraftRoster(payload = {}, options = {}) {
  const trimmedCreatedBy =
    typeof payload.created_by === 'string' ? payload.created_by.trim() : '';

  const body = {
    month: payload.month,
    year: payload.year,
    created_by: trimmedCreatedBy || null,
  };

  const response = await api.post('/api/rosters', body, {
    signal: options.signal,
  });
  return response.data;
}

/**
 * Transition an existing Draft roster to Published status.
 */
export async function publishRoster(rosterId, options = {}) {
  const parsedRosterId = Number(rosterId);
  if (!Number.isInteger(parsedRosterId) || parsedRosterId <= 0) {
    throw new Error('Roster ID must be a positive integer.');
  }

  const response = await api.post(
    `/api/rosters/${parsedRosterId}/publish`,
    null,
    { signal: options.signal }
  );
  return response.data;
}

/**
 * Transition an existing Published roster to Finalised status.
 */
export async function finaliseRoster(rosterId, options = {}) {
  const parsedRosterId = Number(rosterId);
  if (!Number.isInteger(parsedRosterId) || parsedRosterId <= 0) {
    throw new Error('Roster ID must be a positive integer.');
  }

  const response = await api.post(`/api/rosters/${parsedRosterId}/finalise`, null, {
    signal: options.signal,
  });
  return response.data;
}

/**
 * Generate and save monthly Working roster entries for an empty Draft roster.
 */
export async function generateAndSaveRoster(
  rosterId,
  payload = {},
  options = {}
) {
  const parsedRosterId = Number(rosterId);
  if (!Number.isInteger(parsedRosterId) || parsedRosterId <= 0) {
    throw new Error('Roster ID must be a positive integer.');
  }

  const trimmedChangedBy =
    typeof payload.changed_by === 'string' ? payload.changed_by.trim() : '';

  const body = {
    shift_start: payload.shift_start ? payload.shift_start : null,
    shift_end: payload.shift_end ? payload.shift_end : null,
    changed_by: trimmedChangedBy || null,
  };

  const response = await api.post(
    `/api/rosters/${parsedRosterId}/generate`,
    body,
    { signal: options.signal }
  );
  return response.data;
}

/**
 * Fetch read-only dashboard staffing summary and daily/process breakdowns for any roster.
 */
export async function getRosterSummary(rosterId, options = {}) {
  const parsedRosterId = Number(rosterId);
  if (!Number.isInteger(parsedRosterId) || parsedRosterId <= 0) {
    throw new Error('Roster ID must be a positive integer.');
  }

  const response = await api.get(`/api/rosters/${parsedRosterId}/summary`, {
    signal: options.signal,
  });
  return response.data;
}

/**
 * Fetch paginated audit history rows from PostgreSQL roster_entry_audit.
 */
export async function getAuditHistory(params = {}, options = {}) {
  const cleanParams = cleanQueryParams(params);
  const response = await api.get('/api/roster/audit-history', {
    params: cleanParams,
    signal: options.signal,
  });
  return response.data;
}

/**
 * Normalize Axios / FastAPI error responses into predictable UI error metadata.
 */
export function parseRosterApiError(error, options = {}) {
  const { fallbackMessages = {} } = options;

  if (axios.isCancel(error) || error?.code === 'ERR_CANCELED') {
    return { isCanceled: true };
  }

  if (!error?.response) {
    return {
      isCanceled: false,
      status: null,
      kind: 'network',
      message:
        'Unable to reach the FastAPI backend. Confirm the backend server is running and reachable.',
    };
  }

  const { status, data } = error.response;
  const detail =
    typeof data?.detail === 'string'
      ? data.detail
      : Array.isArray(data?.detail)
        ? data.detail
          .map((item) => {
            if (!item?.msg) {
              return null;
            }
            const loc = Array.isArray(item.loc)
              ? item.loc.filter((part) => part !== 'body' && part !== 'query')
              : [];
            return loc.length > 0 ? `${loc.join('.')}: ${item.msg}` : item.msg;
          })
          .filter(Boolean)
          .join('; ')
        : null;

  if (status === 409) {
    return {
      isCanceled: false,
      status: 409,
      kind: 'populated',
      message:
        detail ||
        fallbackMessages[409] ||
        'This Draft roster already contains saved roster entries, so a new monthly preview cannot be generated.',
    };
  }

  if (status === 404) {
    return {
      isCanceled: false,
      status: 404,
      kind: 'not-found',
      message:
        detail ||
        fallbackMessages[404] ||
        'The requested roster or process could not be found.',
    };
  }

  if (status === 400) {
    return {
      isCanceled: false,
      status: 400,
      kind: 'no-draft',
      message:
        detail ||
        fallbackMessages[400] ||
        'No eligible Draft roster was found for the selected month and year.',
    };
  }

  if (status === 422) {
    return {
      isCanceled: false,
      status: 422,
      kind: 'validation',
      message:
        detail ||
        fallbackMessages[422] ||
        'Please select a valid month (1-12) and year (2000-2100).',
    };
  }

  return {
    isCanceled: false,
    status,
    kind: 'server',
    message:
      detail ||
      fallbackMessages[status] ||
      'An unexpected server error occurred while loading dashboard data.',
  };
}
