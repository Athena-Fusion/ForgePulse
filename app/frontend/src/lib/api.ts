import type { CaseMeta, Diagnosis } from "../types";

const live = import.meta.env.VITE_LIVE_API === "true";
export const USE_STATIC_API = !live && (
  import.meta.env.VITE_STATIC_API === "true" ||
  import.meta.env.PROD
);
const API_BASE = live ? "" : (import.meta.env.VITE_API_BASE_URL ??
  (USE_STATIC_API ? new URL("./api", document.baseURI).href : "http://localhost:8000")
).replace(/\/$/, "");

export interface ApiConfig {
  apiKey?: string;
  signal?: AbortSignal;
  reasoning?: "auto" | "off" | "llm";
}

export class AuthenticationRequired extends Error {}
export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message); }
}
export type PilotAccess = "off" | "read" | "write";

async function request(path: string, label: string, config?: ApiConfig, accept = "application/json", method = "GET", body?: unknown) {
  const headers: Record<string, string> = { Accept: accept };
  if (config?.apiKey && !USE_STATIC_API) headers["X-API-Key"] = config.apiKey;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(API_BASE + path, { headers, signal: config?.signal, method, body: JSON.stringify(body) });
  if (response.ok) return response;
  if (response.status === 401 && !USE_STATIC_API) throw new AuthenticationRequired();
  const payload = await response.json().catch(() => null);
  const detail = payload?.detail;
  const message = detail?.issues?.join("；") || detail?.detail ||
    (Array.isArray(detail) ? detail.map(e => e.loc?.slice(1).join(".") + " " + e.msg).join("；") :
    typeof detail === "string" ? detail : response.status);
  throw new ApiError(label + "失败：" + message, response.status);
}

export async function pilotRequest<T>(path: string, config: ApiConfig, method = "GET", body?: unknown): Promise<T> {
  return (await request("/pilot" + path, "试点操作", config, "application/json", method, body)).json();
}

export async function fetchCases(config?: ApiConfig) {
  const response = await request(USE_STATIC_API ? "/cases.json" : "/cases", "案例列表加载", config);
  const access = response.headers.get("X-ForgePulse-Pilot");
  const pilotAccess: PilotAccess = !USE_STATIC_API && (access === "write" || access === "read") ? access : "off";
  return { cases: await response.json() as CaseMeta[], pilotAccess };
}

export async function fetchDiagnosis(caseId: string, config?: ApiConfig): Promise<Diagnosis> {
  const path = "/cases/" + encodeURIComponent(caseId) + (USE_STATIC_API
    ? "/diagnosis.json" : "/diagnosis?reasoning=" + (config?.reasoning ?? "auto"));
  const diagnosis = await (await request(path, "诊断", config)).json();
  if (diagnosis.case_id !== caseId) throw new Error("诊断结果与所选案例不一致，请重试。");
  return diagnosis;
}

export async function downloadReport(caseId: string, config?: ApiConfig) {
  const path = "/cases/" + encodeURIComponent(caseId) + (USE_STATIC_API ? "/report.md" : "/report");
  return downloadMarkdown(path, caseId + ".md", config);
}

export function downloadRepairReport(caseId: string, revision: number, config?: ApiConfig) {
  const path = "/pilot/cases/" + encodeURIComponent(caseId) + "/repairs/" + revision + "/report";
  return downloadMarkdown(path, caseId + "-维修第" + revision + "版-诊断原文.md", config);
}

async function downloadMarkdown(path: string, filename: string, config?: ApiConfig) {
  const response = await request(path, "报告导出", config, "text/markdown");
  const blob = await response.blob();
  if (config?.signal?.aborted) return;
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function formatTime(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleTimeString("zh-CN", {
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

export function percentage(value: number) {
  return Math.round(value * 100) + "%";
}
