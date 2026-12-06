import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { apiClient, ApiError } from "../api/client";
import { s5Api } from "../api/s5Api";
import type { AuthenticatedMe } from "../api/types";

interface AuthContextValue {
  user: AuthenticatedMe | null;
  isAuthenticated: boolean;
  isInitializing: boolean;
  isAuthenticating: boolean;
  authError: string | null;
  signIn: (email: string, password: string, tenantSlug?: string) => Promise<boolean>;
  signOut: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthenticatedMe | null>(null);
  const [isInitializing, setIsInitializing] = useState(true);
  const [isAuthenticating, setIsAuthenticating] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  const signOut = useCallback(async () => {
    try {
      await s5Api.logout();
    } catch {
      // Clear client state even if the server session was already expired or unreachable.
    } finally {
      apiClient.setToken(null);
      setUser(null);
      setAuthError(null);
    }
  }, []);

  useEffect(() => {
    apiClient.setRefreshHandler(async () => {
      try {
        const refreshed = await s5Api.refresh();
        apiClient.setToken(refreshed.access_token);
        setUser(refreshed.user);
        setAuthError(null);
        return refreshed.access_token;
      } catch {
        return null;
      }
    });

    apiClient.setUnauthorizedHandler(() => {
      apiClient.setToken(null);
      setUser(null);
      setAuthError("Your session expired or is unauthorized. Please sign in again.");
    });

    return () => {
      apiClient.setRefreshHandler(null);
      apiClient.setUnauthorizedHandler(null);
    };
  }, []);

  useEffect(() => {
    let active = true;
    const restoreSession = async () => {
      try {
        const refreshed = await s5Api.refresh();
        if (!active) {
          return;
        }
        apiClient.setToken(refreshed.access_token);
        setUser(refreshed.user);
        setAuthError(null);
      } catch {
        if (!active) {
          return;
        }
        apiClient.setToken(null);
        setUser(null);
      } finally {
        if (active) {
          setIsInitializing(false);
        }
      }
    };

    void restoreSession();
    return () => {
      active = false;
    };
  }, []);

  const signIn = useCallback(
    async (email: string, password: string, tenantSlug?: string): Promise<boolean> => {
      const normalizedEmail = email.trim().toLowerCase();
      if (!normalizedEmail || !password) {
        setAuthError("Please enter your email address and password.");
        return false;
      }
      setIsAuthenticating(true);
      setAuthError(null);
      try {
        const res = await s5Api.login({
          email: normalizedEmail,
          password,
          tenant_slug: tenantSlug?.trim() ? tenantSlug.trim().toLowerCase() : undefined,
        });
        apiClient.setToken(res.access_token);
        setUser(res.user);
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
    },
    [],
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: user !== null,
        isInitializing,
        isAuthenticating,
        authError,
        signIn,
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
