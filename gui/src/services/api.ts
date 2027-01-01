export const DEFAULT_HUB_URL = "https://91.134.65.7/api/v1";

let hubUrl = DEFAULT_HUB_URL;

// address of the community hub, from the settings
export function setHubUrl(url: string) {
  hubUrl = url.trim().replace(/\/+$/, "") || DEFAULT_HUB_URL;
}

// the hub answered and refused
export class HubError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

interface FieldError {
  loc?: (string | number)[];
  msg: string;
}

// the content of an answer; an error status is thrown with the message of the API
async function readBody(res: Response): Promise<unknown> {
  const text = await res.text();
  let body;
  try {
    body = JSON.parse(text);
  } catch {
    // a proxy answered in place of the hub
    if (res.ok) throw new Error("This address does not answer like a hub");
    // an HTML page would not help
    throw new HubError(text && text.length < 200 && !text.includes("<") ? text : `${res.status} ${res.statusText}`, res.status);
  }
  if (res.ok) return body;

  const detail: string | FieldError[] | undefined = body.detail;
  if (Array.isArray(detail)) {
    throw new HubError(detail.map(e => `${e.loc?.[e.loc.length - 1] ?? "?"}: ${e.msg}`).join("\n"), res.status);
  }
  throw new HubError(detail || res.statusText, res.status);
}

async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${hubUrl}${endpoint}`, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });

  const body = await readBody(res);
  return body as T;
}

export interface UserOut {
  id: number;
  username: string;
  email: string;
  full_name: string | null;
  created_at: string;
}

export interface TokenOut {
  access_token: string;
  token_type: string;
}

export function register(username: string, email: string, password: string, full_name?: string) {
  return request<UserOut>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ username, email, password, full_name: full_name || null }),
  });
}

export function login(email: string, password: string) {
  return request<TokenOut>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function getMe(token: string, signal?: AbortSignal) {
  return request<UserOut>("/users/me", {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  });
}

export interface PackageOut {
  id: number;
  name: string;
  version: string;
  description: string | null;
  arch: string;
  machine: string;
  depends: string[];
  kind: "built" | "unbuilt";
  owner_id: number;
  archive_filename: string;
  config_filename: string;
  checksum: string;
  size: number;
  created_at: string;
}

export function searchPackages(q?: string, signal?: AbortSignal) {
  const qs = q?.trim() ? `?q=${encodeURIComponent(q.trim())}` : "";
  return request<PackageOut[]>(`/packages${qs}`, { signal });
}

export function getPackage(id: number, signal?: AbortSignal) {
  return request<PackageOut>(`/packages/${id}`, { signal });
}

// Multipart upload: build the FormData in the caller and let the browser set
// the multipart boundary — do NOT force Content-Type here (request() would set
// application/json and break the parsing server-side).
export async function uploadPackage(form: FormData, token: string): Promise<PackageOut> {
  const res = await fetch(`${hubUrl}/packages`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  });

  const body = await readBody(res);
  return body as PackageOut;
}

// the hub serves each built package as a source holding only that package
export function sourceUrl(id: number): string {
  return `${hubUrl}/packages/${id}/source`;
}

export function downloadUrl(id: number): string {
  return `${hubUrl}/packages/${id}/download`;
}

export async function deletePackage(id: number, token: string): Promise<void> {
  const res = await fetch(`${hubUrl}/packages/${id}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) await readBody(res);
}
