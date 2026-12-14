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
// Render free services can cold-start on the first auth request; do not abort signup/login after 20s.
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
   // Accept a UTF-8 BOM and surrounding whitespace: both can appear after proxies.
   // Parse JSON even when a proxy or hosting platform sends the wrong content-type.
   try { data = JSON.parse(text.replace(/^\\uFEFF/, "").trim()); jsonParsed = true; } catch { data = null; }
  }
  if (!response.ok) {
   const detail = typeof data === "object" && data ? data?.detail ?? data?.message : null;
   const validation = Array.isArray(detail) ? detail.map((x: any) => x?.msg).filter(Boolean).join("، ") : detail;
   // Show short plain-text upstream errors, but never leak HTML pages or stack traces.
   const plainText = !data && text && !/<\s*(html|!doctype|body|head)/i.test(text)
    ? text.replace(/\s+/g, " ").trim().slice(0, 240)
    : "";
   const safeMessage = typeof validation === "string" && validation.trim()
    ? validation
    : plainText || "سرویس آوا پاسخ خطا داد (HTTP " + response.status + "). چند لحظه بعد دوباره تلاش کنید.";
   throw new ApiError(String(safeMessage), response.status, response.status >= 500 || response.status === 429);
  }
  if (response.status === 204 || !text.trim()) return undefined as T;
  if (!jsonParsed) {
   const isHtml = /text\/html|<\s*(html|!doctype|body|head)/i.test(contentType + " " + text.slice(0, 120));
   const preview = path.startsWith("/auth/") ? "[auth response omitted]" : text.replace(/\s+/g, " ").trim().slice(0, 160);
   const category = isHtml ? "unexpected_html" : "malformed_json";
   console.warn("[AVA_API_RESPONSE_PARSE]", JSON.stringify({ request_id: requestId, path, method: init.method || "GET", status: response.status, content_type: contentType, category, body_preview: isHtml ? "[HTML omitted]" : preview }));
   throw new ApiError(`پاسخ HTTP ${response.status} برای ${path} JSON معتبر نبود (${contentType || "Content-Type نامشخص"}). شناسه پیگیری: ${requestId}. درخواست ممکن است ثبت شده باشد؛ پیش از ارسال مجدد وضعیت را بررسی کنید.`, response.status, false, requestId, category);
  }
  return data as T;
 } catch (e) {
  if (e instanceof ApiError) throw e;
  if (e instanceof DOMException && e.name === "AbortError") throw new ApiError(path.startsWith("/auth/") ? "سرویس ورود و ثبت‌نام در حال بیدار شدن است یا پاسخ آن طول کشیده؛ تا ۲ دقیقه منتظر ماندیم و زمان تمام شد. چند دقیقه بعد دوباره تلاش کن." : "زمان پاسخ سرور تمام شد؛ دوباره تلاش کنید", 0, true);
  throw new ApiError("ارتباط با سرور برقرار نشد؛ اینترنت و آدرس API را بررسی کنید", 0, true);
 } finally { window.clearTimeout(timer); }
}
const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });
export const api = {
 guestSession: async () => {
  const result = await request<{ access_token: string; expires_in: number; user: { id: string; guest: boolean } }>("/auth/guest", post({}));
  if (!result || typeof result.access_token !== "string" || result.access_token.split(".").length !== 3 || !result.user?.id || result.user.guest !== true) {
   throw new ApiError("سرور نشست مهمان را ساخت اما پاسخ آن توکن معتبر نداشت. درخواست مجدد خودکار انجام نشد.", 502, false);
  }
  setAccessToken(result.access_token); return result;
 },
 register: (full_name: string, email: string, password: string) => request<{ message: string }>("/auth/register", post({ full_name, email, password })),
 verifyEmail: (token: string) => request<{ message: string }>("/auth/verify-email", post({ token })),
 resendVerification: (email: string) => request<{ message: string }>("/auth/resend-verification", post({ email })),
 requestPasswordReset: (email: string) => request<{ message: string }>("/auth/forgot-password", post({ email })),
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
