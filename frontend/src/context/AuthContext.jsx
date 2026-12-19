import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import * as api from "../lib/api.js";

const AuthContext = createContext(null);
export const useAuth = () => useContext(AuthContext);

// sessionStorage (not localStorage): the JWT disappears when the tab closes.
const KEY = "rag_console_token";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);       // { user_id, tenant_id, email, full_name, role, department }
  const [booting, setBooting] = useState(() => !!sessionStorage.getItem(KEY));
  const [busy, setBusy] = useState(null);       // email currently logging in (for button spinners)
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);

  const clear = useCallback((message) => {
    sessionStorage.removeItem(KEY);
    api.setToken(null);
    setUser(null);
    if (message) setNotice(message);
  }, []);

  // Any 401 on an authenticated call means the token expired or the user was deactivated.
  useEffect(() => {
    api.setUnauthorizedHandler(() => clear("Your session expired. Please sign in again."));
  }, [clear]);

  // Restore the session after a page refresh.
  useEffect(() => {
    const saved = sessionStorage.getItem(KEY);
    if (!saved) return;
    api.setToken(saved);
    api.me().then(setUser).catch(() => clear()).finally(() => setBooting(false));
  }, [clear]);

  const loginWith = useCallback(async (email, password) => {
    setBusy(email);
    setError(null);
    setNotice(null);
    try {
      const { access_token } = await api.login(email, password);
      api.setToken(access_token);
      const profile = await api.me();
      sessionStorage.setItem(KEY, access_token);
      setUser(profile);
      return true;
    } catch (e) {
      api.setToken(null);
      setError(e.message);
      return false;
    } finally {
      setBusy(null);
    }
  }, []);

  const value = useMemo(
    () => ({ user, booting, busy, error, notice, loginWith, logout: () => clear() }),
    [user, booting, busy, error, notice, loginWith, clear],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
