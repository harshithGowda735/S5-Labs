/** Centralized runtime configuration for the S5 frontend. */

export const APP_CONFIG = {
  apiBaseUrl: (import.meta.env.VITE_API_BASE_URL ?? "/api/v1").replace(/\/+$/, ""),
} as const;
