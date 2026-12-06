import { APP_CONFIG } from "../config/env";
import type { ProblemDetails } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly title: string;
  readonly detail: string;
  readonly correlationId?: string;

  constructor(status: number, title: string, detail: string, correlationId?: string) {
    super(detail || title);
    this.name = "ApiError";
    this.status = status;
    this.title = title;
    this.detail = detail;
    this.correlationId = correlationId;
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  body?: unknown;
  formData?: FormData;
  headers?: Record<string, string>;
  tokenOverride?: string;
}

export class ApiClient {
  private token: string | null = null;
  private onUnauthorized: (() => void) | null = null;

  setToken(token: string | null): void {
    this.token = token;
  }

  getToken(): string | null {
    return this.token;
  }

  setUnauthorizedHandler(handler: (() => void) | null): void {
    this.onUnauthorized = handler;
  }

  async request<T>(path: string, options: RequestOptions = {}): Promise<T> {
    const { method = "GET", body, formData, headers = {}, tokenOverride } = options;
    const activeToken = tokenOverride ?? this.token;

    const reqHeaders: Record<string, string> = { ...headers };
    if (activeToken) {
      reqHeaders.Authorization = `Bearer ${activeToken}`;
    }
    let reqBody: BodyInit | undefined;
    if (formData) {
      reqBody = formData;
    } else if (body !== undefined) {
      reqHeaders["Content-Type"] = "application/json";
      reqBody = JSON.stringify(body);
    }

    const url = `${APP_CONFIG.apiBaseUrl}${path.startsWith("/") ? path : `/${path}`}`;
    const res = await fetch(url, {
      method,
      headers: reqHeaders,
      body: reqBody,
    });

    if (!res.ok) {
      let title = res.statusText || "Request failed";
      let detail = `HTTP ${res.status}`;
      let correlationId: string | undefined;
      try {
        const parsed = (await res.json()) as ProblemDetails;
        title = parsed.title || title;
        detail = parsed.detail || detail;
        correlationId = parsed.correlation_id;
      } catch {
        // Non-JSON error body
      }
      if (res.status === 401 && !tokenOverride && this.onUnauthorized) {
        this.onUnauthorized();
      }
      throw new ApiError(res.status, title, detail, correlationId);
    }

    if (res.status === 204) {
      return undefined as T;
    }
    return (await res.json()) as T;
  }
}

export const apiClient = new ApiClient();
