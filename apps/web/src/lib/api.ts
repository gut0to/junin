/**
 * Thin client for the Junin API (same origin, cookie session + CSRF header).
 * Errors follow RFC 9457 problem+json from the backend.
 */

export const API_PREFIX = "/api/v1";

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly fieldErrors: { loc: string[]; msg: string }[];
  readonly requestId: string | undefined;

  constructor(status: number, code: string, message: string, fieldErrors: { loc: string[]; msg: string }[] = [], requestId?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.fieldErrors = fieldErrors;
    this.requestId = requestId;
  }
}

let csrfToken: string | null = null;

export function setCsrfToken(token: string | null): void {
  csrfToken = token;
}

function csrfFromCookie(): string | null {
  if (typeof document === "undefined") return null;
  for (const part of document.cookie.split(";")) {
    const [rawName, ...rest] = part.trim().split("=");
    if (rawName === "junin_csrf" || rawName === "__Host-junin_csrf") return decodeURIComponent(rest.join("="));
  }
  return null;
}

type Query = Record<string, string | number | boolean | null | undefined>;

export function buildQuery(query?: Query): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) {
    if (v === undefined || v === null || v === "") continue;
    params.set(k, String(v));
  }
  const s = params.toString();
  return s ? `?${s}` : "";
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PATCH" | "PUT" | "DELETE";
  query?: Query;
  json?: unknown;
  form?: FormData;
  signal?: AbortSignal;
}

const UNSAFE = new Set(["POST", "PATCH", "PUT", "DELETE"]);

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const method = opts.method ?? (opts.json !== undefined || opts.form ? "POST" : "GET");
  const headers: Record<string, string> = { Accept: "application/json" };
  let body: BodyInit | undefined;
  if (opts.form) {
    body = opts.form;
  } else if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  if (UNSAFE.has(method)) {
    const token = csrfToken ?? csrfFromCookie();
    if (token) headers["X-CSRF-Token"] = token;
  }
  let resp: Response;
  try {
    resp = await fetch(`${API_PREFIX}${path}${buildQuery(opts.query)}`, {
      method,
      headers,
      body,
      credentials: "same-origin",
      cache: "no-store",
      signal: opts.signal,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError(0, "network_error", "Sem conexão com o servidor. Verifique a internet e tente novamente.");
  }
  if (resp.status === 204) return undefined as T;
  const text = await resp.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!resp.ok) {
    const p = (data ?? {}) as { code?: string; detail?: string; errors?: { loc: string[]; msg: string }[]; request_id?: string };
    const fallback = resp.status >= 500 ? "Erro no servidor. Tente novamente em instantes." : "Não foi possível concluir a operação.";
    throw new ApiError(resp.status, p.code ?? "http_error", p.detail ?? fallback, p.errors ?? [], p.request_id);
  }
  return data as T;
}

/** GET a binary download (e.g. a .zip). Errors still come back as problem+json. */
export async function requestBlob(path: string): Promise<Blob> {
  let resp: Response;
  try {
    resp = await fetch(`${API_PREFIX}${path}`, { method: "GET", credentials: "same-origin", cache: "no-store" });
  } catch {
    throw new ApiError(0, "network_error", "Sem conexão com o servidor. Verifique a internet e tente novamente.");
  }
  if (!resp.ok) {
    let p: { code?: string; detail?: string; request_id?: string } = {};
    try {
      p = (await resp.json()) as typeof p;
    } catch {
      p = {};
    }
    throw new ApiError(resp.status, p.code ?? "http_error", p.detail ?? "Não foi possível concluir a operação.", [], p.request_id);
  }
  return resp.blob();
}

export const api = {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => request<T>(path, { method: "GET", query, signal }),
  post: <T>(path: string, json?: unknown) => request<T>(path, { method: "POST", json: json ?? {} }),
  patch: <T>(path: string, json: unknown) => request<T>(path, { method: "PATCH", json }),
  del: <T = void>(path: string, query?: Query) => request<T>(path, { method: "DELETE", query }),
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: "POST", form }),
};

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "validation_error" && err.fieldErrors.length) {
      const first = err.fieldErrors[0];
      const field = first?.loc.filter((x) => x !== "body").join(".");
      return field ? `${err.message} (${field}: ${first?.msg})` : err.message;
    }
    return err.message;
  }
  if (err instanceof Error) return err.message;
  return "Erro inesperado.";
}
