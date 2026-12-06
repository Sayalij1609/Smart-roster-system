export const SCHEDULE_STATUS_OPTIONS = [
  'Working',
  'Weekly Off',
  'Leave',
  'Comp-Off',
  'Public Holiday Off',
];

export const ALLOWED_SCHEDULE_STATUSES = new Set(SCHEDULE_STATUS_OPTIONS);

const MONTH_NAMES = [
  'January',
  'February',
  'March',
  'April',
  'May',
  'June',
  'July',
  'August',
  'September',
  'October',
  'November',
  'December',
];

export function formatRosterMonthName(monthNumber) {
  const index = Number(monthNumber) - 1;
  return MONTH_NAMES[index] || `Month ${monthNumber}`;
}

export function getMonthDateBounds(year, month) {
  const numericYear = Number(year);
  const numericMonth = Number(month);
  if (
    !Number.isInteger(numericYear) ||
    !Number.isInteger(numericMonth) ||
    numericMonth < 1 ||
    numericMonth > 12
  ) {
    return null;
  }

  const mm = String(numericMonth).padStart(2, '0');
  const lastDay = new Date(numericYear, numericMonth, 0).getDate();
  const dd = String(lastDay).padStart(2, '0');
  return {
    min: `${numericYear}-${mm}-01`,
    max: `${numericYear}-${mm}-${dd}`,
  };
}

export function normalizeTimeForInput(rawTime) {
  const trimmed = String(rawTime ?? '').trim();
  if (!trimmed) {
    return '';
  }

  const match = /^(\d{2}:\d{2})(?::(\d{2}))?$/.exec(trimmed);
  if (!match) {
    return trimmed;
  }

  if (!match[2] || match[2] === '00') {
    return match[1];
  }
  return `${match[1]}:${match[2]}`;
}

export function validateShiftWindow(shiftStart, shiftEnd) {
  const start = String(shiftStart ?? '').trim();
  const end = String(shiftEnd ?? '').trim();
  if (!start || !end) {
    return { valid: true, error: null };
  }

  const comparableStart = start.length === 5 ? `${start}:00` : start;
  const comparableEnd = end.length === 5 ? `${end}:00` : end;
  if (comparableEnd <= comparableStart) {
    return {
      valid: false,
      error: 'Shift End must be later than Shift Start when both are provided.',
    };
  }

  return { valid: true, error: null };
}

export function parsePositiveInt(rawValue, label, options = {}) {
  const { required = false } = options;
  const trimmed = String(rawValue ?? '').trim();

  if (!trimmed) {
    if (required) {
      return {
        value: null,
        error: `${label} is required and must be a positive integer.`,
      };
    }
    return { value: null, error: null };
  }

  if (!/^[1-9]\d*$/.test(trimmed)) {
    return {
      value: null,
      error: `${label} must be a positive integer (1 or greater).`,
    };
  }

  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed) || parsed <= 0) {
    return {
      value: null,
      error: `${label} is out of valid numeric range.`,
    };
  }

  return { value: parsed, error: null };
}

export function validateDateInRosterPeriod(rawDate, month, year) {
  const trimmed = String(rawDate ?? '').trim();
  if (!trimmed) {
    return {
      value: null,
      error: 'Roster Date is required.',
    };
  }

  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed);
  if (!match) {
    return {
      value: null,
      error: 'Roster Date must be in YYYY-MM-DD format.',
    };
  }

  const y = Number(match[1]);
  const m = Number(match[2]);
  const d = Number(match[3]);
  const check = new Date(Date.UTC(y, m - 1, d));
  const isValidCalendarDate =
    check.getUTCFullYear() === y &&
    check.getUTCMonth() === m - 1 &&
    check.getUTCDate() === d;

  if (!isValidCalendarDate) {
    return {
      value: null,
      error: 'Roster Date is not a valid calendar date.',
    };
  }

  if (y !== Number(year) || m !== Number(month)) {
    return {
      value: null,
      error: `Roster Date must fall within ${formatRosterMonthName(month)} ${year}.`,
    };
  }

  return { value: trimmed, error: null };
}
