import api from './api';
import { parseMasterApiError } from './masterDataService';

export const PG_WEEKDAYS = [
  { value: 0, label: 'Sunday', short: 'Sun' },
  { value: 1, label: 'Monday', short: 'Mon' },
  { value: 2, label: 'Tuesday', short: 'Tue' },
  { value: 3, label: 'Wednesday', short: 'Wed' },
  { value: 4, label: 'Thursday', short: 'Thu' },
  { value: 5, label: 'Friday', short: 'Fri' },
  { value: 6, label: 'Saturday', short: 'Sat' },
];

export const AVAILABILITY_TYPE_OPTIONS = ['Available', 'Weekly Off'];
export const LEAVE_STATUS_OPTIONS = [
  'Pending',
  'Approved',
  'Rejected',
  'Cancelled',
];
export const LEAVE_TYPE_SUGGESTIONS = ['Casual', 'Sick'];
export const COMPOFF_STATUS_OPTIONS = [
  'Pending',
  'Approved',
  'Used',
  'Rejected',
  'Expired',
];
export const OPERATING_TYPE_SUGGESTIONS = ['Weekly', 'Fixed'];

const OPERATIONAL_FIELD_SPECS = {
  availability: {
    requiredInts: ['employee_id'],
    zeroBasedInts: ['day_of_week'],
    requiredStrings: ['availability_type', 'effective_from'],
    optionalStrings: ['effective_to'],
  },
  leave: {
    requiredInts: ['employee_id'],
    zeroBasedInts: [],
    requiredStrings: ['start_date', 'end_date', 'leave_type'],
    optionalStrings: ['reason', 'approved_by'],
    defaultStatus: 'Pending',
  },
  compOff: {
    requiredInts: ['employee_id'],
    zeroBasedInts: [],
    requiredStrings: ['earned_date'],
    optionalStrings: ['off_date', 'approved_by'],
    defaultStatus: 'Pending',
  },
  holidayCalendar: {
    requiredInts: [],
    zeroBasedInts: [],
    requiredStrings: ['calendar_name'],
    optionalStrings: ['description'],
    defaultStatus: 'Active',
  },
  publicHoliday: {
    requiredInts: ['calendar_id'],
    zeroBasedInts: [],
    requiredStrings: ['holiday_name', 'holiday_date'],
    optionalStrings: ['description'],
  },
  holidayCalendarBrand: {
    requiredInts: ['calendar_id', 'brand_id'],
    zeroBasedInts: [],
    requiredStrings: ['effective_from'],
    optionalStrings: ['effective_to'],
  },
  processRule: {
    requiredInts: ['process_id'],
    zeroBasedInts: [],
    requiredStrings: ['operating_type', 'effective_from'],
    optionalStrings: ['effective_to'],
  },
};

function cleanQueryParams(params = {}) {
  return Object.fromEntries(
    Object.entries(params).filter(([, value]) => {
      if (value === undefined || value === null) {
        return false;
      }
      if (typeof value === 'string') {
        return value.trim() !== '';
      }
      return true;
    })
  );
}

function normalizePositiveInt(value) {
  if (value === '' || value === null || value === undefined) {
    return null;
  }
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed > 0 ? parsed : null;
}

function normalizeWeekdayInt(value) {
  if (value === '' || value === null || value === undefined) {
    return null;
  }
  const parsed = Number(value);
  return Number.isInteger(parsed) && parsed >= 0 && parsed <= 6 ? parsed : null;
}

function normalizeDayRules(dayRules) {
  if (!Array.isArray(dayRules)) {
    return [];
  }
  return [...dayRules]
    .map((item) => {
      const isOperational = Boolean(item.is_operational);
      const parsedMin = Number(item.minimum_staff ?? 0);
      return {
        day_of_week: Number(item.day_of_week),
        is_operational: isOperational,
        minimum_staff: isOperational
          ? Number.isInteger(parsedMin) && parsedMin >= 0
            ? parsedMin
            : 0
          : 0,
      };
    })
    .sort((a, b) => a.day_of_week - b.day_of_week);
}

function normalizeOperationalFieldValue(entityKey, field, rawValue) {
  const spec = OPERATIONAL_FIELD_SPECS[entityKey];
  if (!spec) {
    throw new Error(`Unknown operational entity key: ${entityKey}`);
  }

  if (field === 'day_rules' && entityKey === 'processRule') {
    return normalizeDayRules(rawValue);
  }

  if (spec.requiredInts.includes(field)) {
    return normalizePositiveInt(rawValue);
  }

  if (spec.zeroBasedInts.includes(field)) {
    return normalizeWeekdayInt(rawValue);
  }

  if (spec.requiredStrings.includes(field) || (spec.defaultStatus && field === 'status')) {
    return String(rawValue ?? '').trim();
  }

  if (spec.optionalStrings.includes(field)) {
    const trimmed = String(rawValue ?? '').trim();
    return trimmed === '' ? null : trimmed;
  }

  return rawValue;
}

function getAllowedFields(entityKey, spec) {
  return [
    ...spec.requiredInts,
    ...spec.zeroBasedInts,
    ...spec.requiredStrings,
    ...spec.optionalStrings,
    ...(spec.defaultStatus ? ['status'] : []),
    ...(entityKey === 'processRule' ? ['day_rules'] : []),
  ];
}

export function sanitizeOperationalPayload(
  entityKey,
  payload = {},
  { isPatch = false } = {}
) {
  const spec = OPERATIONAL_FIELD_SPECS[entityKey];
  if (!spec) {
    throw new Error(`Unknown operational entity key: ${entityKey}`);
  }

  const allowedFields = getAllowedFields(entityKey, spec);
  const result = {};

  for (const field of allowedFields) {
    const hasField = Object.hasOwn(payload, field);
    if (isPatch && !hasField) {
      continue;
    }

    if (!hasField && !isPatch) {
      if (field === 'status' && spec.defaultStatus) {
        result.status = spec.defaultStatus;
      } else if (spec.optionalStrings.includes(field)) {
        result[field] = null;
      }
      continue;
    }

    if (field === 'day_rules' && payload.day_rules === undefined) {
      continue;
    }

    result[field] = normalizeOperationalFieldValue(entityKey, field, payload[field]);
  }

  return result;
}

export function buildChangedOperationalPayload(
  entityKey,
  originalRecord = {},
  draftValues = {}
) {
  const spec = OPERATIONAL_FIELD_SPECS[entityKey];
  if (!spec) {
    throw new Error(`Unknown operational entity key: ${entityKey}`);
  }

  const allowedFields = getAllowedFields(entityKey, spec);
  const diff = {};

  for (const field of allowedFields) {
    if (!Object.hasOwn(draftValues, field)) {
      continue;
    }
    const prevValue = normalizeOperationalFieldValue(
      entityKey,
      field,
      originalRecord?.[field]
    );
    const nextValue = normalizeOperationalFieldValue(
      entityKey,
      field,
      draftValues[field]
    );

    if (field === 'day_rules') {
      if (JSON.stringify(prevValue) !== JSON.stringify(nextValue)) {
        diff[field] = nextValue;
      }
    } else if (prevValue !== nextValue) {
      diff[field] = nextValue;
    }
  }

  return {
    changedCount: Object.keys(diff).length,
    payload: diff,
  };
}

function createOperationalClient(basePath, entityKey) {
  return {
    async list(params = {}, options = {}) {
      const response = await api.get(basePath, {
        params: cleanQueryParams(params),
        signal: options.signal,
      });
      return response.data;
    },

    async getById(id, options = {}) {
      const response = await api.get(`${basePath}/${id}`, {
        signal: options.signal,
      });
      return response.data;
    },

    async create(payload, options = {}) {
      const body = sanitizeOperationalPayload(entityKey, payload, { isPatch: false });
      const response = await api.post(basePath, body, {
        signal: options.signal,
      });
      return response.data;
    },

    async update(id, payload, options = {}) {
      const body = sanitizeOperationalPayload(entityKey, payload, { isPatch: true });
      const response = await api.patch(`${basePath}/${id}`, body, {
        signal: options.signal,
      });
      return response.data;
    },

    async remove(id, options = {}) {
      const response = await api.delete(`${basePath}/${id}`, {
        signal: options.signal,
      });
      return response.data;
    },
  };
}

const availabilityClient = createOperationalClient(
  '/api/employee-availability',
  'availability'
);
const leavesClient = createOperationalClient('/api/leaves', 'leave');
const compOffsClient = createOperationalClient('/api/comp-offs', 'compOff');
const holidayCalendarsClient = createOperationalClient(
  '/api/holiday-calendars',
  'holidayCalendar'
);
const publicHolidaysClient = createOperationalClient(
  '/api/public-holidays',
  'publicHoliday'
);
const calendarBrandsClient = createOperationalClient(
  '/api/holiday-calendar-brands',
  'holidayCalendarBrand'
);
const processRulesClient = createOperationalClient(
  '/api/process-rules',
  'processRule'
);

export const listAvailability = availabilityClient.list;
export const getAvailability = availabilityClient.getById;
export const createAvailability = availabilityClient.create;
export const updateAvailability = availabilityClient.update;
export const deleteAvailability = availabilityClient.remove;

export async function setupWeeklyAvailability(payload, options = {}) {
  const body = {
    employee_id: normalizePositiveInt(payload.employee_id),
    effective_from: String(payload.effective_from ?? '').trim(),
    effective_to: String(payload.effective_to ?? '').trim() || null,
    days: Array.isArray(payload.days)
      ? payload.days.map((item) => ({
          day_of_week: Number(item.day_of_week),
          availability_type: String(item.availability_type ?? '').trim(),
        }))
      : [],
  };
  const response = await api.post(
    '/api/employee-availability/weekly-setup',
    body,
    { signal: options.signal }
  );
  return response.data;
}

export const listLeaves = leavesClient.list;
export const getLeave = leavesClient.getById;
export const createLeave = leavesClient.create;
export const updateLeave = leavesClient.update;
export const deleteLeave = leavesClient.remove;

export const listCompOffs = compOffsClient.list;
export const getCompOff = compOffsClient.getById;
export const createCompOff = compOffsClient.create;
export const updateCompOff = compOffsClient.update;
export const deleteCompOff = compOffsClient.remove;

export const listHolidayCalendars = holidayCalendarsClient.list;
export const getHolidayCalendar = holidayCalendarsClient.getById;
export const createHolidayCalendar = holidayCalendarsClient.create;
export const updateHolidayCalendar = holidayCalendarsClient.update;
export const deleteHolidayCalendar = holidayCalendarsClient.remove;

export const listPublicHolidays = publicHolidaysClient.list;
export const getPublicHoliday = publicHolidaysClient.getById;
export const createPublicHoliday = publicHolidaysClient.create;
export const updatePublicHoliday = publicHolidaysClient.update;
export const deletePublicHoliday = publicHolidaysClient.remove;

export const listHolidayCalendarBrands = calendarBrandsClient.list;
export const getHolidayCalendarBrand = calendarBrandsClient.getById;
export const createHolidayCalendarBrand = calendarBrandsClient.create;
export const updateHolidayCalendarBrand = calendarBrandsClient.update;
export const deleteHolidayCalendarBrand = calendarBrandsClient.remove;

export const listProcessRules = processRulesClient.list;
export const getProcessRule = processRulesClient.getById;
export const createProcessRule = processRulesClient.create;
export const updateProcessRule = processRulesClient.update;
export const deleteProcessRule = processRulesClient.remove;

export function parseOperationalError(error, fallbackMessages = {}) {
  return parseMasterApiError(error, fallbackMessages);
}

export async function listEmployeePreferences(params = {}, options = {}) {
  const clean = Object.fromEntries(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '')
  );
  const response = await api.get('/api/preferences', {
    params: clean,
    signal: options.signal,
  });
  return response.data;
}

export async function upsertEmployeePreference(employeeId, payload = {}, options = {}) {
  const response = await api.put(
    `/api/employees/${Number(employeeId)}/preferences`,
    payload,
    { signal: options.signal }
  );
  return response.data;
}

export async function deleteEmployeePreference(employeeId, options = {}) {
  const response = await api.delete(
    `/api/employees/${Number(employeeId)}/preferences`,
    { signal: options.signal }
  );
  return response.data;
}
