const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const tokenKey = "ava_access_token";
export type Voice = { id: string; name: string; gender: string; description: string; provider: string };
export type PodcastInput = { topic: string; duration_minutes: number; format: string; tone: string; audience: string; speakers: number; voice_id: string; visibility?: 'private' | 'public'; sources?: string[] };
export type Podcast = { id: string; title: string; topic: string; duration_minutes: number; status: string; created_at: string; audio_url?: string; script?: string; voice_id?: string; visibility?: 'private' | 'public' };
export type GenerationJob = { id: string; status: "queued" | "processing" | "completed" | "failed" | "cancelled"; progress: number; message: string; podcast_id?: string; error?: string; script?: string; audio_url?: string };
export class ApiError extends Error { constructor(message: string, public status: number, public retryable: boolean, public requestId?: string, public category?: string) { super(message); } }
export function setAccessToken(token: string | null) { if (token) localStorage.setItem(tokenKey, token); else localStorage.removeItem(tokenKey); }
export function getAccessToken() { return localStorage.getItem(tokenKey); }
async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
 if (!baseUrl) throw new ApiError("VITE_API_BASE_URL تنظیم نشده است", 0, false);
 const controller = new AbortController();
const timeoutMs = path.startsWith("/auth/") ? 120000 : 30000;
const timer = window.setTimeout(() => controller.abort(), timeoutMs);
 const headers = new Headers(init.headers); if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
 headers.set("Accept", "application/json");
 const requestId = headers.get("X-Request-ID") || (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);
 headers.set("X-Request-ID", requestId);
 const token = getAccessToken(); if (token) headers.set("Authorization", "Bearer " + token);
 try {
  const response = await fetch(baseUrl + path, { ...init, headers, signal: init.signal ?? controller.signal });
  const contentType = response.headers.get("content-type") || "";
  const text = await response.text();
  let data: any = null;
  let jsonParsed = false;
  if (text) {
   try {
    let cleaned = text;
    if (cleaned.charCodeAt(0) === 0xFEFF) cleaned = cleaned.slice(1);
    data = JSON.parse(cleaned);
    jsonParsed = true;
   } catch {
    data = text;
   }
  }
  if (!response.ok) {
   const detail = (jsonParsed && data && (data.detail ?? data.message)) || text || response.statusText;
   throw new ApiError(String(detail), response.status, response.status >= 500, requestId);
  }
  if (!jsonParsed && response.status !== 204) {
   throw new ApiError("پاسخ نامعتبر از سرور", response.status, true, requestId, "invalid_json");
  }
  return data as T;
 } catch (error) {
  if (error instanceof ApiError) throw error;
  if ((error as any)?.name === "AbortError") throw new ApiError("زمان درخواست به پایان رسید", 0, true, requestId, "timeout");
  throw new ApiError(String((error as Error)?.message || error), 0, true, requestId, "network");
 } finally {
  window.clearTimeout(timer);
 }
}
const post = (body: unknown) => ({ method: "POST", body: JSON.stringify(body) });
export const api = {
 register: (email: string, password: string, full_name?: string) => request<{ message: string }>("/auth/register", post({ email, password, full_name })),
 verifyEmail: (token: string) => request<{ message: string }>("/auth/verify-email", post({ token })),
 forgotPassword: (email: string) => request<{ message: string }>("/auth/forgot-password", post({ email })),
 resetPassword: (token: string, password: string) => request<{ message: string }>("/auth/reset-password", post({ token, password })),
 login: (email: string, password: string) => request<{ access_token: string; user: unknown }>("/auth/login", post({ email, password })).then(result => { setAccessToken(result.access_token); return result; }),
 me: () => request<{ id: string; email: string }>("/auth/me"),
 voices: () => request<{ voices: Voice[] }>("/voices/catalog"),
 podcasts: () => request<{ podcasts: Podcast[] }>("/podcasts/projects"),
 publicPodcasts: () => request<{ podcasts: Podcast[] }>("/podcasts/public"),
 updatePodcast: (id: string, patch: { visibility?: 'private' | 'public'; title?: string }) => request<Podcast>("/podcasts/projects/" + encodeURIComponent(id), { method: "PATCH", body: JSON.stringify(patch) }),
 podcast: (id: string) => request<Podcast>("/podcasts/projects/" + encodeURIComponent(id)),
 createPodcast: (input: PodcastInput) => request<Podcast>("/podcasts/projects", post(input)),
 sources: (podcastId?: string) => request<{ sources: any[] }>("/sources/sources" + (podcastId ? "?podcast_id=" + encodeURIComponent(podcastId) : "")),
 addSource: (body: { url?: string; text?: string; title?: string; podcast_id?: string }) => request<any>("/sources/sources", post(body)),
 deleteSource: (id: string) => request<void>("/sources/sources/" + encodeURIComponent(id), { method: "DELETE" }),
 createJob: (input: PodcastInput, podcastId?: string) => request<GenerationJob>("/generation/jobs", post({ ...input, podcast_id: podcastId })),
 job: (id: string) => request<GenerationJob>("/generation/jobs/" + encodeURIComponent(id)),
 cancelJob: (id: string) => request<GenerationJob>("/generation/jobs/" + encodeURIComponent(id) + "/cancel", { method: "POST" }),
 audio: async (path: string) => {
  if (!baseUrl) throw new ApiError("VITE_API_BASE_URL تنظیم نشده است", 0, false);
  const headers = new Headers();
  const token = getAccessToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  const response = await fetch(baseUrl + path, { headers });
  if (!response.ok) {
   const text = await response.text();
   let detail = text;
   try { const data = JSON.parse(text); detail = data?.detail ?? data?.message ?? text; } catch {}
   throw new ApiError(String(detail || "دریافت فایل صوتی ناموفق بود"), response.status, response.status >= 500);
  }
  return URL.createObjectURL(await response.blob());
 }
};
