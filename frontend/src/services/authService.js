import api, {
  AUTH_STORAGE_KEY,
  clearStoredAuth,
  getStoredAuth,
  setStoredAuth,
} from './api';

export { AUTH_STORAGE_KEY, clearStoredAuth, getStoredAuth, setStoredAuth };

export async function loginOpsManager({ username, password }, options = {}) {
  const response = await api.post(
    '/api/auth/login',
    { username, password },
    { signal: options.signal }
  );
  return response.data;
}

export async function fetchCurrentOpsManager(options = {}) {
  const response = await api.get('/api/auth/me', {
    signal: options.signal,
  });
  return response.data;
}

export async function fetchDemoCredentials(options = {}) {
  const response = await api.get('/api/auth/demo-credentials', {
    signal: options.signal,
  });
  return response.data;
}

export async function logoutOpsManager(options = {}) {
  try {
    await api.post('/api/auth/logout', null, { signal: options.signal });
  } catch {
    // Ignore logout network error; client token removal completes sign-out
  }
}
