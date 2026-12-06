import { useCallback, useEffect, useRef, useState } from 'react';
import { parseMasterApiError } from '../services/masterDataService';

const DEFAULT_FALLBACK_KEY = 'default';

/**
 * Fetch paginated master-data list resources with cancellation and stale-response protection.
 */
export function useMasterListQuery(listFn, params = {}, options = {}) {
  const { enabled = true, externalTick = 0 } = options;
  const [internalTick, setInternalTick] = useState(0);
  const [state, setState] = useState({
    queryKey: null,
    data: null,
    error: null,
  });

  const requestIdRef = useRef(0);
  const serializedParams = JSON.stringify(params || {});
  const activeKey = enabled
    ? `${serializedParams}|${internalTick}|${externalTick}`
    : null;

  const reload = useCallback(() => {
    setInternalTick((prev) => prev + 1);
  }, []);

  useEffect(() => {
    if (!enabled || !activeKey || typeof listFn !== 'function') {
      return undefined;
    }

    const requestId = requestIdRef.current + 1;
    requestIdRef.current = requestId;
    const controller = new AbortController();
    const parsedParams = JSON.parse(serializedParams);

    listFn(parsedParams, { signal: controller.signal })
      .then((responseData) => {
        if (requestIdRef.current !== requestId) {
          return;
        }
        setState({
          queryKey: activeKey,
          data: responseData,
          error: null,
        });
      })
      .catch((err) => {
        if (requestIdRef.current !== requestId) {
          return;
        }
        const parsedError = parseMasterApiError(err);
        if (parsedError.isCanceled) {
          return;
        }
        setState({
          queryKey: activeKey,
          data: null,
          error: parsedError,
        });
      });

    return () => {
      controller.abort();
    };
  }, [enabled, listFn, activeKey, serializedParams]);

  const isCurrent = Boolean(activeKey) && state.queryKey === activeKey;
  const loading = Boolean(enabled && activeKey && !isCurrent);
  const data = isCurrent ? state.data : null;
  const error = isCurrent ? state.error : null;

  return {
    data,
    items: data?.items || [],
    pagination: {
      page: data?.page || params?.page || 1,
      pageSize: data?.page_size || params?.page_size || 20,
      totalCount: data?.total_count || 0,
      totalPages: data?.total_pages || 1,
      hasNext: Boolean(data?.has_next),
      hasPrevious: Boolean(data?.has_previous),
      key: DEFAULT_FALLBACK_KEY,
    },
    loading,
    error,
    reload,
  };
}
