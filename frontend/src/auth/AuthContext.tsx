import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { apiClient, ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { AuthenticatedMe } from "../api/types";

interface AuthContextValue {
  user: AuthenticatedMe | null;
  isAuthenticated: boolean;
  isAuthenticating: boolean;
  authError: string | null;
  signInWithToken: (jwtToken: string) => Promise<boolean>;
  signOut: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthenticatedMe | null>(null);
  const [isAuthenticating, setIsAuthenticating] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const signOut = useCallback(() => {
    apiClient.setToken(null);
    setUser(null);
    setAuthError(null);
  }, []);

  useEffect(() => {
    apiClient.setUnauthorizedHandler(() => {
      apiClient.setToken(null);
      setUser(null);
      setAuthError("Your session expired or is unauthorized. Please sign in again.");
    });
    return () => apiClient.setUnauthorizedHandler(null);
  }, []);

  const signInWithToken = useCallback(async (jwtToken: string): Promise<boolean> => {
    const trimmed = jwtToken.trim();
    if (!trimmed) {
      setAuthError("Please enter a valid Bearer JWT.");
      return false;
    }
    setIsAuthenticating(true);
    setAuthError(null);
    try {
      const me = await s5Api.getMe(trimmed);
      apiClient.setToken(trimmed);
      setUser(me);
      return true;
    } catch (err) {
      apiClient.setToken(null);
      setUser(null);
      if (err instanceof ApiError) {
        setAuthError(err.detail);
      } else {
        setAuthError("Unable to reach the S5 backend API.");
      }
      return false;
    } finally {
      setIsAuthenticating(false);
    }
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: user !== null,
        isAuthenticating,
        authError,
        signInWithToken,
        signOut,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
