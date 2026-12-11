import { createContext, useCallback, useContext, useEffect, useState } from 'react';
import {
  fetchCurrentUser,
  loginWithGoogle as apiLoginWithGoogle,
  loginWithPassword as apiLoginWithPassword,
  logoutUser as apiLogoutUser,
  registerWithPassword as apiRegisterWithPassword,
} from '../services/api';

export const AuthContext = createContext(undefined);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState(null);

  const refreshUser = useCallback(async (signal) => {
    try {
      const current = await fetchCurrentUser(signal);
      setUser(current);
      setAuthError(null);
      return current;
    } catch (err) {
      if (err.name === 'AbortError') return null;
      if (err.status === 401 || err.status === 403) {
        setUser(null);
        setAuthError(null);
        return null;
      }
      // Network or 5xx error: do not silently discard an existing session
      setAuthError(err.message || 'Unable to verify session with server.');
      return null;
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    refreshUser(controller.signal);
    return () => controller.abort();
  }, [refreshUser]);

  const loginWithGoogle = useCallback(async (credential) => {
    setAuthError(null);
    const res = await apiLoginWithGoogle(credential);
    setUser(res.user);
    return res;
  }, []);

  const registerWithPassword = useCallback(async ({ fullName, email, password }) => {
    setAuthError(null);
    const res = await apiRegisterWithPassword({
      full_name: fullName,
      email,
      password,
    });
    setUser(res.user);
    return res;
  }, []);

  const loginWithPassword = useCallback(async ({ email, password }) => {
    setAuthError(null);
    const res = await apiLoginWithPassword({ email, password });
    setUser(res.user);
    return res;
  }, []);

  const logout = useCallback(async () => {
    await apiLogoutUser();
    setUser(null);
    setAuthError(null);
  }, []);

  const value = {
    user,
    loading,
    isAuthenticated: Boolean(user),
    authError,
    loginWithGoogle,
    registerWithPassword,
    loginWithPassword,
    logout,
    refreshUser,
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  return useContext(AuthContext);
}
