import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from "react";
import { ApiError, apiClient } from "../api/client";
import type {
  EvalTokenPayload,
  LoginPayload,
  ProfileUpdatePayload,
  RegisterPayload,
  UserProfile,
} from "../types/api";

const TOKEN_STORAGE_KEY = "twiggy_genie_jwt";

function readStoredToken(): string | null {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY) || localStorage.getItem(TOKEN_STORAGE_KEY);
}

interface AuthContextValue {
  token: string | null;
  user: UserProfile | null;
  loading: boolean;
  error: string | null;
  login: (payload: LoginPayload, rememberMe?: boolean) => Promise<void>;
  register: (payload: RegisterPayload) => Promise<void>;
  loginEval: (payload: EvalTokenPayload) => Promise<void>;
  updateProfile: (payload: ProfileUpdatePayload) => Promise<void>;
  logout: () => void;
  clearError: () => void;
}

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(() => readStoredToken());
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(token));
  const [error, setError] = useState<string | null>(null);
  const fetchedTokenRef = useRef<string | null>(null);

  const logout = useCallback(() => {
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    fetchedTokenRef.current = null;
    setToken(null);
    setUser(null);
    setError(null);
  }, []);

  useEffect(() => {
    if (!token) {
      setLoading(false);
      return;
    }
    if (fetchedTokenRef.current === token) {
      setLoading(false);
      return;
    }
    let cancelled = false;
    setLoading(true);
    fetchedTokenRef.current = token;
    apiClient
      .getProfile(token)
      .then((profile) => {
        if (!cancelled) {
          setUser(profile);
          setError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          if (err instanceof ApiError && err.status === 401) {
            logout();
            setError("Session expired. Please sign in again.");
          } else {
            fetchedTokenRef.current = null;
            setError(err instanceof Error ? err.message : "Failed to load profile.");
          }
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [token, logout]);

  const login = async (payload: LoginPayload, rememberMe = false) => {
    setError(null);
    const res = await apiClient.login(payload);
    sessionStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    if (rememberMe) {
      localStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    } else {
      sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    }
    fetchedTokenRef.current = res.access_token;
    setToken(res.access_token);
    setUser(res.user);
  };

  const register = async (payload: RegisterPayload) => {
    setError(null);
    const res = await apiClient.register(payload);
    sessionStorage.setItem(TOKEN_STORAGE_KEY, res.access_token);
    fetchedTokenRef.current = res.access_token;
    setToken(res.access_token);
    setUser(res.user);
  };

  const loginEval = async (payload: EvalTokenPayload) => {
    setError(null);
    const res = await apiClient.evalToken(payload);
    const profile = await apiClient.getProfile(res.token);
    sessionStorage.setItem(TOKEN_STORAGE_KEY, res.token);
    fetchedTokenRef.current = res.token;
    setToken(res.token);
    setUser(profile);
  };

  const updateProfile = async (payload: ProfileUpdatePayload) => {
    if (!token) return;
    setError(null);
    const updated = await apiClient.updateProfile(token, payload);
    setUser(updated);
  };

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        loading,
        error,
        login,
        register,
        loginEval,
        updateProfile,
        logout,
        clearError: () => setError(null),
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
