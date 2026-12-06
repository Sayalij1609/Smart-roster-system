import api from './api';
import { parseRosterApiError } from './rosterService';

export const MASTER_STATUS_OPTIONS = ['Active', 'Inactive'];

const DEFAULT_MASTER_FALLBACKS = {
  400: 'Invalid master data input. Please check the fields and try again.',
  404: 'The requested master record could not be found.',
  409: 'This change conflicts with an existing record or active references.',
  422: 'One or more fields failed validation.',
  500: 'Server error while processing the master data request.',
};

const ENTITY_FIELD_SPECS = {
  employee: {
    requiredStrings: ['employee_code', 'full_name'],
    optionalStrings: ['email', 'phone', 'joining_date'],
    requiredInts: [],
    optionalInts: ['pod_id'],
    hasStatus: true,
  },
  brand: {
    requiredStrings: ['brand_code', 'brand_name'],
    optionalStrings: ['description'],
    requiredInts: [],
    optionalInts: [],
    hasStatus: true,
  },
  process: {
    requiredStrings: ['process_code', 'process_name'],
    optionalStrings: ['description'],
    requiredInts: ['brand_id'],
    optionalInts: [],
    hasStatus: true,
  },
  pod: {
    requiredStrings: ['pod_name'],
    optionalStrings: ['description'],
    requiredInts: [],
    optionalInts: [],
    hasStatus: true,
  },
  employeeAssignment: {
    requiredStrings: ['start_date'],
    optionalStrings: ['end_date'],
    requiredInts: ['employee_id', 'brand_id', 'process_id'],
    optionalInts: [],
    hasStatus: true,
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

export function normalizeMasterFieldValue(entityKey, field, rawValue) {
  const spec = ENTITY_FIELD_SPECS[entityKey];
  if (!spec) {
    throw new Error(`Unknown master data entity key: ${entityKey}`);
  }

  if (spec.requiredStrings.includes(field) || (spec.hasStatus && field === 'status')) {
    return String(rawValue ?? '').trim();
  }

  if (spec.optionalStrings.includes(field)) {
    const trimmed = String(rawValue ?? '').trim();
    return trimmed === '' ? null : trimmed;
  }

  if (spec.requiredInts.includes(field) || spec.optionalInts.includes(field)) {
    return normalizePositiveInt(rawValue);
  }

  return rawValue;
}

function getAllowedFields(spec) {
  return [
    ...spec.requiredInts,
    ...spec.optionalInts,
    ...spec.requiredStrings,
    ...spec.optionalStrings,
    ...(spec.hasStatus ? ['status'] : []),
  ];
}

export function sanitizeMasterPayload(entityKey, payload = {}, { isPatch = false } = {}) {
  const spec = ENTITY_FIELD_SPECS[entityKey];
  if (!spec) {
    throw new Error(`Unknown master data entity key: ${entityKey}`);
  }

  const allowedFields = getAllowedFields(spec);
  const result = {};

  for (const field of allowedFields) {
    const hasField = Object.hasOwn(payload, field);
    if (isPatch && !hasField) {
      continue;
    }

    if (!hasField && !isPatch) {
      if (field === 'status' && spec.hasStatus) {
        result.status = 'Active';
      } else if (spec.optionalStrings.includes(field) || spec.optionalInts.includes(field)) {
        result[field] = null;
      }
      continue;
    }

    result[field] = normalizeMasterFieldValue(entityKey, field, payload[field]);
  }

  return result;
}

export function buildChangedMasterPayload(entityKey, originalRecord = {}, draftValues = {}) {
  const spec = ENTITY_FIELD_SPECS[entityKey];
  if (!spec) {
    throw new Error(`Unknown master data entity key: ${entityKey}`);
  }

  const allowedFields = getAllowedFields(spec);
  const diff = {};

  for (const field of allowedFields) {
    if (!Object.hasOwn(draftValues, field)) {
      continue;
    }
    const prevValue = normalizeMasterFieldValue(entityKey, field, originalRecord?.[field]);
    const nextValue = normalizeMasterFieldValue(entityKey, field, draftValues[field]);
    if (prevValue !== nextValue) {
      diff[field] = nextValue;
    }
  }

  return {
    changedCount: Object.keys(diff).length,
    payload: diff,
  };
}

function createMasterResourceClient(basePath, entityKey) {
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
      const body = sanitizeMasterPayload(entityKey, payload, { isPatch: false });
      const response = await api.post(basePath, body, {
        signal: options.signal,
      });
      return response.data;
    },

    async update(id, payload, options = {}) {
      const body = sanitizeMasterPayload(entityKey, payload, { isPatch: true });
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

const employeesClient = createMasterResourceClient('/api/employees', 'employee');
const brandsClient = createMasterResourceClient('/api/brands', 'brand');
const processesClient = createMasterResourceClient('/api/processes', 'process');
const podsClient = createMasterResourceClient('/api/pods', 'pod');
const assignmentsClient = createMasterResourceClient(
  '/api/employee-assignments',
  'employeeAssignment'
);

export const listEmployees = employeesClient.list;
export const getEmployee = employeesClient.getById;
export const createEmployee = employeesClient.create;
export const updateEmployee = employeesClient.update;
export const deleteEmployee = employeesClient.remove;

export const listBrands = brandsClient.list;
export const getBrand = brandsClient.getById;
export const createBrand = brandsClient.create;
export const updateBrand = brandsClient.update;
export const deleteBrand = brandsClient.remove;

export const listProcesses = processesClient.list;
export const getProcess = processesClient.getById;
export const createProcess = processesClient.create;
export const updateProcess = processesClient.update;
export const deleteProcess = processesClient.remove;

export const listPods = podsClient.list;
export const getPod = podsClient.getById;
export const createPod = podsClient.create;
export const updatePod = podsClient.update;
export const deletePod = podsClient.remove;

export const listEmployeeAssignments = assignmentsClient.list;
export const getEmployeeAssignment = assignmentsClient.getById;
export const createEmployeeAssignment = assignmentsClient.create;
export const updateEmployeeAssignment = assignmentsClient.update;
export const deleteEmployeeAssignment = assignmentsClient.remove;

/**
 * Normalize Axios/FastAPI errors for master data workflows using shared parser.
 */
export function parseMasterApiError(error, fallbackMessages = {}) {
  const parsed = parseRosterApiError(error, {
    fallbackMessages: {
      ...DEFAULT_MASTER_FALLBACKS,
      ...fallbackMessages,
    },
  });

  if (parsed.status === 409) {
    return { ...parsed, kind: 'conflict' };
  }
  if (parsed.status === 400) {
    return { ...parsed, kind: 'bad-request' };
  }
  return parsed;
}
