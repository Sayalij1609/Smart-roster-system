import { useCallback, useEffect, useState } from 'react';
import {
  clearStoredAuth,
  fetchCurrentOpsManager,
  getStoredAuth,
  loginOpsManager,
  logoutOpsManager,
  setStoredAuth,
} from '../services/authService';
import { AuthContext } from './authContextObject';

export function AuthProvider({ children }) {
  const [authState, setAuthState] = useState(() => {
    const stored = getStoredAuth();
    if (!stored?.token) {
      return { status: 'unauthenticated', user: null };
    }
    return { status: 'checking', user: stored.user || null };
  });

  useEffect(() => {
    if (authState.status !== 'checking') {
      return undefined;
    }

    let ignore = false;
    const controller = new AbortController();

    fetchCurrentOpsManager({ signal: controller.signal })
      .then((res) => {
        if (ignore) {
          return;
        }
        const stored = getStoredAuth();
        if (stored?.token) {
          setStoredAuth({ token: stored.token, user: res.user });
        }
        setAuthState({ status: 'authenticated', user: res.user });
      })
      .catch((err) => {
        if (ignore || err?.code === 'ERR_CANCELED') {
          return;
        }
        clearStoredAuth();
        setAuthState({ status: 'unauthenticated', user: null });
      });

    return () => {
      ignore = true;
      controller.abort();
    };
  }, [authState.status]);

  const signIn = useCallback(async ({ username, password }) => {
    const data = await loginOpsManager({ username, password });
    setStoredAuth({ token: data.access_token, user: data.user });
    setAuthState({ status: 'authenticated', user: data.user });
    return data;
  }, []);

  const signOut = useCallback(async () => {
    clearStoredAuth();
    setAuthState({ status: 'unauthenticated', user: null });
    await logoutOpsManager();
  }, []);

  return (
    <AuthContext.Provider
      value={{
        status: authState.status,
        user: authState.user,
        isAuthenticated: authState.status === 'authenticated',
        isChecking: authState.status === 'checking',
        signIn,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}
