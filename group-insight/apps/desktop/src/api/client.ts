export class ApiError extends Error {
  code: string;
  status: number;

  constructor(message: string, code: string, status: number) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export function authToken(): string {
  return window.groupInsight?.token || localStorage.getItem("gi_token") || import.meta.env.VITE_API_TOKEN || "";
}

export function setToken(token: string) {
  localStorage.setItem("gi_token", token);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${authToken()}`);
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(path, { ...init, headers });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ message: "请求失败", code: "http_error" }));
    throw new ApiError(payload.message || "请求失败", payload.code || "http_error", response.status);
  }
  const type = response.headers.get("content-type") || "";
  if (type.includes("application/json")) return response.json() as Promise<T>;
  return response as T;
}

export async function download(path: string, body: unknown, filename: string) {
  const headers = new Headers({ Authorization: `Bearer ${authToken()}`, "Content-Type": "application/json" });
  const response = await fetch(path, { method: "POST", headers, body: JSON.stringify(body) });
  if (!response.ok) {
    const payload = await response.json().catch(() => ({ message: "导出失败", code: "http_error" }));
    throw new ApiError(payload.message || "导出失败", payload.code || "http_error", response.status);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
