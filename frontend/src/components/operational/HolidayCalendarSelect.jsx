import { useState } from 'react';
import { parseMasterApiError } from '../../services/masterDataService';
import { createHolidayCalendar } from '../../services/operationalSetupService';

function HolidayCalendarSelect({
  id = 'holiday-calendar-select',
  value = '',
  onChange,
  calendars = [],
  loading = false,
  error = null,
  disabled = false,
  onlyActive = false,
  onCalendarCreated,
  onOpenCalendars = null,
}) {
  const [showInlineCreate, setShowInlineCreate] = useState(false);
  const [newCalendarName, setNewCalendarName] = useState('');
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState(null);
  const [createdCalendars, setCreatedCalendars] = useState([]);

  const mergedCalendars = [...calendars];
  for (const createdItem of createdCalendars) {
    if (
      !mergedCalendars.some(
        (c) => String(c.calendar_id) === String(createdItem.calendar_id)
      )
    ) {
      mergedCalendars.push(createdItem);
    }
  }

  const options = onlyActive
    ? mergedCalendars.filter(
        (c) =>
          String(c.status).toLowerCase() === 'active' ||
          String(c.calendar_id) === String(value)
      )
    : mergedCalendars;

  const isEmpty = !loading && !error && options.length === 0;

  async function handleCreateCalendar() {
    const trimmed = newCalendarName.trim();
    if (!trimmed) {
      setCreateError('Please enter a calendar name.');
      return;
    }

    setCreating(true);
    setCreateError(null);
    try {
      const created = await createHolidayCalendar({
        calendar_name: trimmed,
        status: 'Active',
      });
      if (created?.calendar_id !== undefined && created?.calendar_id !== null) {
        setCreatedCalendars((prev) => [
          created,
          ...prev.filter(
            (c) => String(c.calendar_id) !== String(created.calendar_id)
          ),
        ]);
        onChange?.(String(created.calendar_id));
      }
      if (onCalendarCreated) {
        await onCalendarCreated(created);
      }
      setNewCalendarName('');
      setShowInlineCreate(false);
    } catch (err) {
      const parsed = parseMasterApiError(err);
      if (!parsed.isCanceled) {
        setCreateError(
          parsed.message || 'Unable to create holiday calendar.'
        );
      }
    } finally {
      setCreating(false);
    }
  }

  function handleInlineKeyDown(event) {
    if (event.key === 'Enter') {
      event.preventDefault();
      event.stopPropagation();
      if (!creating) {
        handleCreateCalendar();
      }
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between gap-2">
        <label
          htmlFor={id}
          className="block text-xs font-semibold tracking-wide text-slate-700 uppercase"
        >
          Holiday Calendar <span className="text-rose-600">*</span>
        </label>
        <button
          type="button"
          disabled={disabled || creating}
          onClick={() => {
            setCreateError(null);
            setShowInlineCreate((prev) => !prev);
          }}
          className="text-xs font-semibold text-blue-700 hover:text-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {showInlineCreate ? 'Cancel' : '+ New Calendar'}
        </button>
      </div>

      {showInlineCreate ? (
        <div className="space-y-2 rounded-lg border border-blue-200 bg-blue-50/70 p-3">
          <div className="text-xs font-medium text-blue-950">
            Quick-create an Active Holiday Calendar
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              type="text"
              value={newCalendarName}
              disabled={creating}
              onChange={(e) => {
                setCreateError(null);
                setNewCalendarName(e.target.value);
              }}
              onKeyDown={handleInlineKeyDown}
              placeholder="e.g. India National Holidays"
              className="h-9 flex-1 rounded-lg border border-blue-200 bg-white px-3 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none"
            />
            <button
              type="button"
              disabled={creating || !newCalendarName.trim()}
              onClick={handleCreateCalendar}
              className="h-9 rounded-lg bg-blue-700 px-3 text-xs font-semibold text-white hover:bg-blue-800 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {creating ? 'Creating...' : 'Create & Select'}
            </button>
          </div>
          {createError ? (
            <p className="text-xs font-medium text-rose-700">{createError}</p>
          ) : null}
        </div>
      ) : null}

      <select
        id={id}
        required
        disabled={disabled || loading}
        value={value}
        onChange={(e) => onChange?.(e.target.value)}
        className="h-10 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm text-slate-900 focus:border-blue-600 focus:ring-2 focus:ring-blue-100 focus:outline-none disabled:bg-slate-50 disabled:text-slate-500"
      >
        {loading ? (
          <option value="">Loading calendars...</option>
        ) : options.length === 0 ? (
          <option value="">
            No calendars available — click + New Calendar above
          </option>
        ) : (
          <>
            <option value="">Select Calendar...</option>
            {options.map((c) => (
              <option key={c.calendar_id} value={String(c.calendar_id)}>
                {c.calendar_name}
                {String(c.status).toLowerCase() !== 'active'
                  ? ` (${c.status})`
                  : ''}
              </option>
            ))}
          </>
        )}
      </select>

      {error ? (
        <p className="text-xs font-medium text-rose-700">
          Unable to load calendars: {error.message || 'Request failed'}
        </p>
      ) : isEmpty ? (
        <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          {onlyActive && mergedCalendars.length > 0 ? (
            <span>
              All existing calendars are Inactive. Create a new Active calendar
              above
            </span>
          ) : (
            <span>
              No holiday calendars created yet. Click{' '}
              <span className="font-semibold">+ New Calendar</span> above to
              create one right away
            </span>
          )}
          {onOpenCalendars ? (
            <>
              {' '}
              or{' '}
              <button
                type="button"
                onClick={onOpenCalendars}
                className="font-semibold text-amber-950 underline hover:text-blue-800"
              >
                manage Holiday Calendars
              </button>
              .
            </>
          ) : (
            '.'
          )}
        </div>
      ) : null}
    </div>
  );
}

export default HolidayCalendarSelect;
