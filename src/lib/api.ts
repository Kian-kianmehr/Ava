const baseUrl = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const tokenKey = "ava_access_token";
export type Voice = { id: string; name: string; gender: string; description: string; provider: string };
export type PodcastInput = { topic: string; duration_minutes: number; format: string; tone: string; audience: string; speakers: number; voice_id: string; visibility?: 'private' | 'public'; sources?: string[]; description?: string; title?: string };
export type Podcast = {
  id: string; title: string; topic: string; duration_minutes: number; status: string; created_at: string | number;
  audio_url?: string; script?: string; tts_script?: string; voice_id?: string; visibility?: 'private' | 'public';
  description?: string; cover_url?: string; like_count?: number; comment_count?: number; play_count?: number;
  liked?: boolean; bookmarked?: boolean; user_id?: string;
  creator?: { user_id: string; username?: string; display_name?: string; avatar_url?: string };
  position_seconds?: number; duration_seconds?: number;
};
export type GenerationJob = { id: string; status: "queued" | "processing" | "completed" | "failed" | "cancelled"; progress: number; message: string; podcast_id?: string; error?: string; script?: string; tts_script?: string; audio_url?: string };
export type Profile = {
  user_id: string; username?: string; display_name?: string; bio?: string; avatar_url?: string;
  follower_count?: number; following_count?: number; episode_count?: number; total_plays?: number;
  is_following?: boolean; podcasts?: Podcast[];
};
export type Notification = {
  id: string; user_id: string; type: string; actor_id?: string; podcast_id?: string; comment_id?: string;
  message?: string; read: number | boolean; created_at: number;
};
export type Comment = {
  id: string; podcast_id: string; user_id: string; parent_id?: string; body: string;
  created_at: number; username?: string; display_name?: string; avatar_url?: string;
};
export class ApiError extends Error {
  constructor(message: string, public status: number, public retryable: boolean, public requestId?: string, public category?: string) {
    super(message);
  }
}
export function setAccessToken(token: string | null) {
  if (token) localStorage.setItem(tokenKey, token);
  else localStorage.removeItem(tokenKey);
}
export function getAccessToken() { return localStorage.getItem(tokenKey); }

function looksLikeHtml(text: string): boolean {
  const t = (text || "").trim().toLowerCase();
  return t.startsWith("<!doctype") || t.startsWith("<html") || t.includes("<body") || t.includes("<head");
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  if (!baseUrl) throw new ApiError("VITE_API_BASE_URL تنظیم نشده است", 0, false);
  const controller = new AbortController();
  // Generation job status can briefly wait for a sleeping Render service to wake.
  const timeoutMs = path.startsWith("/auth/") || path.startsWith("/generation/jobs/") ? 120000 : 30000;
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  headers.set("Accept", "application/json");
  const requestId = headers.get("X-Request-ID") || (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);
  headers.set("X-Request-ID", requestId);
  const token = getAccessToken();
  if (token) headers.set("Authorization", "Bearer " + token);
  try {
    const response = await fetch(baseUrl + path, { ...init, headers, signal: init.signal ?? controller.signal });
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
      if (jsonParsed && data && (data.detail != null || data.message != null)) {
        throw new ApiError(String(data.detail ?? data.message), response.status, response.status >= 500, requestId);
      }
      if (text && looksLikeHtml(text)) {
        throw new ApiError(`HTTP ${response.status}`, response.status, response.status >= 500, requestId, "html_error");
      }
      if (text && text.length < 300 && !looksLikeHtml(text)) {
        throw new ApiError(String(text).trim(), response.status, response.status >= 500, requestId);
      }
      throw new ApiError(`HTTP ${response.status}`, response.status, response.status >= 500, requestId);
    }

    if (response.status === 204) {
      return undefined as T;
    }

    if (!jsonParsed) {
      if (looksLikeHtml(text || "")) {
        console.warn("[AVA_API_RESPONSE_PARSE]", `unexpected HTML response requestId=${requestId}`);
        throw new ApiError("پاسخ نامعتبر از سرور دریافت شد؛ پیش از ارسال مجدد وضعیت را بررسی کنید", response.status, false, requestId, "unexpected_html");
      }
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
  // AuthPage + tests call register(name, email, password)
  register: (full_name: string, email: string, password: string) =>
    request<{ message: string }>("/auth/register", post({ email, password, full_name })),
  verifyEmail: (token: string) => request<{ message: string }>("/auth/verify-email", post({ token })),
  forgotPassword: (email: string) => request<{ message: string }>("/auth/forgot-password", post({ email })),
  requestPasswordReset: (email: string) => request<{ message: string }>("/auth/forgot-password", post({ email })),
  resendVerification: (email: string) => request<{ message: string }>("/auth/resend-verification", post({ email })),
  resetPassword: (token: string, password: string) =>
    request<{ message: string }>("/auth/reset-password", post({ token, password })),
  login: (email: string, password: string) =>
    request<{ access_token: string; user: unknown }>("/auth/login", post({ email, password })).then(result => {
      setAccessToken(result.access_token);
      return result;
    }),
  guestSession: () =>
    request<{ access_token: string; expires_in?: number; user: { id: string; guest?: boolean } }>("/auth/guest", post({})).then(result => {
      setAccessToken(result.access_token);
      return result;
    }),
  me: () => request<{ id: string; email: string }>("/auth/me"),
  logout: () => { setAccessToken(null); },
  voices: () => request<{ voices: Voice[] }>("/voices/catalog"),
  podcasts: () => request<{ podcasts: Podcast[] }>("/podcasts/projects"),
  publicPodcasts: () => request<{ podcasts: Podcast[] }>("/podcasts/public"),
  publicPodcast: (id: string) => request<Podcast>("/podcasts/public/" + encodeURIComponent(id)),
  updatePodcast: (id: string, patch: { visibility?: 'private' | 'public'; title?: string; status?: string; description?: string; script?: string; tts_script?: string; audio_url?: string }) =>
    request<Podcast>("/podcasts/projects/" + encodeURIComponent(id), { method: "PATCH", body: JSON.stringify(patch) }),
  podcast: (id: string) => request<Podcast>("/podcasts/projects/" + encodeURIComponent(id)),
  createPodcast: (input: PodcastInput) => request<Podcast>("/podcasts/projects", post(input)),
  sources: (podcastId?: string) =>
    request<{ sources: any[] }>("/sources/sources" + (podcastId ? "?podcast_id=" + encodeURIComponent(podcastId) : "")),
  addSource: (body: { url?: string; text?: string; title?: string; podcast_id?: string }) =>
    request<any>("/sources/sources", post(body)),
  deleteSource: (id: string) => request<void>("/sources/sources/" + encodeURIComponent(id), { method: "DELETE" }),
  createJob: (input: PodcastInput, podcastId?: string) =>
    request<GenerationJob>("/generation/jobs", post({ ...input, podcast_id: podcastId })),
  job: (id: string) => request<GenerationJob>("/generation/jobs/" + encodeURIComponent(id)),
  cancelJob: (id: string) =>
    request<GenerationJob>("/generation/jobs/" + encodeURIComponent(id) + "/cancel", { method: "POST" }),
  audio: async (path: string) => {
    if (!baseUrl) throw new ApiError("VITE_API_BASE_URL تنظیم نشده است", 0, false);
    const headers = new Headers();
    const token = getAccessToken();
    if (token) headers.set("Authorization", "Bearer " + token);
    const controller = new AbortController();
    // Keep the timeout active through the full MP3 body download, not just response headers.
    const timer = window.setTimeout(() => controller.abort(), 180000);
    try {
      const response = await fetch(baseUrl + path, { headers, signal: controller.signal });
      if (!response.ok) {
        const text = await response.text();
        let detail = text;
        try { const data = JSON.parse(text); detail = data?.detail ?? data?.message ?? text; } catch {}
        if (looksLikeHtml(detail)) detail = `HTTP ${response.status}`;
        throw new ApiError(String(detail || "دریافت فایل صوتی ناموفق بود"), response.status, response.status >= 500);
      }
      const blob = await response.blob();
      if (!blob.size) throw new ApiError("فایل صوتی خالی از سرور دریافت شد؛ دریافت دوباره را امتحان کنید", 502, true, undefined, "empty_audio");
      return URL.createObjectURL(blob);
    } catch (error) {
      if (error instanceof ApiError) throw error;
      if ((error as any)?.name === "AbortError") {
        throw new ApiError("دریافت فایل صوتی بیش از زمان مجاز طول کشید؛ می‌توانید دوباره تلاش کنید", 0, true, undefined, "audio_timeout");
      }
      throw new ApiError("ارتباط هنگام دریافت فایل صوتی قطع شد؛ تلاش مجدد امن است", 0, true, undefined, "audio_network");
    } finally {
      window.clearTimeout(timer);
    }
  },
  /** Prefer a signed https URL for the media element; blob-fetch if the server has no meta endpoint. */
  playbackUrl: async (path: string) => {
    const join = path.includes("?") ? "&" : "?";
    try {
      const meta = await request<{ signed_url?: string }>(path + join + "meta=1");
      if (meta && typeof meta.signed_url === "string" && meta.signed_url.startsWith("https://")) {
        return meta.signed_url;
      }
    } catch {
      /* Older deployments return audio bytes for this query. Fall back below. */
    }
    return api.audio(path);
  },
  // Social / discovery
  home: () => request<{
    trending: Podcast[]; recent: Podcast[]; from_following: Podcast[];
    continue_listening: Podcast[]; new_creators: Profile[];
  }>("/podcasts/home"),
  search: (q: string) =>
    request<{ query: string; episodes: Podcast[]; creators: Profile[] }>("/podcasts/search?q=" + encodeURIComponent(q)),
  followingFeed: () => request<{ podcasts: Podcast[] }>("/podcasts/feed/following"),
  myProfile: () => request<Profile>("/podcasts/profiles/me"),
  updateProfile: (patch: { username?: string; display_name?: string; bio?: string; avatar_url?: string }) =>
    request<Profile>("/podcasts/profiles/me", { method: "PATCH", body: JSON.stringify(patch) }),
  profile: (userId: string) => request<Profile>("/podcasts/profiles/" + encodeURIComponent(userId)),
  follow: (userId: string) => request<{ ok: boolean; following: boolean }>("/podcasts/follows/" + encodeURIComponent(userId), { method: "POST" }),
  unfollow: (userId: string) => request<void>("/podcasts/follows/" + encodeURIComponent(userId), { method: "DELETE" }),
  followers: (userId: string) => request<{ followers: Profile[] }>("/podcasts/follows/" + encodeURIComponent(userId) + "/followers"),
  following: (userId: string) => request<{ following: Profile[] }>("/podcasts/follows/" + encodeURIComponent(userId) + "/following"),
  like: (podcastId: string) => request<{ ok: boolean; liked: boolean }>("/podcasts/likes/" + encodeURIComponent(podcastId), { method: "POST" }),
  unlike: (podcastId: string) => request<void>("/podcasts/likes/" + encodeURIComponent(podcastId), { method: "DELETE" }),
  myLikes: () => request<{ podcasts: Podcast[] }>("/podcasts/likes"),
  bookmark: (podcastId: string) => request<{ ok: boolean; bookmarked: boolean }>("/podcasts/bookmarks/" + encodeURIComponent(podcastId), { method: "POST" }),
  unbookmark: (podcastId: string) => request<void>("/podcasts/bookmarks/" + encodeURIComponent(podcastId), { method: "DELETE" }),
  myBookmarks: () => request<{ podcasts: Podcast[] }>("/podcasts/bookmarks"),
  comments: (podcastId: string) => request<{ comments: Comment[] }>("/podcasts/comments/" + encodeURIComponent(podcastId)),
  addComment: (podcastId: string, body: string, parent_id?: string) =>
    request<Comment>("/podcasts/comments/" + encodeURIComponent(podcastId), post({ body, parent_id })),
  deleteComment: (commentId: string) =>
    request<void>("/podcasts/comments/" + encodeURIComponent(commentId), { method: "DELETE" }),
  notifications: (unreadOnly = false) =>
    request<{ notifications: Notification[]; unread_count: number }>("/podcasts/notifications" + (unreadOnly ? "?unread_only=true" : "")),
  markNotificationsRead: (ids?: string[]) =>
    request<{ ok: boolean }>("/podcasts/notifications/read", post(ids ? { ids } : {})),
  saveListening: (podcastId: string, position_seconds: number, duration_seconds = 0, completed = false) =>
    request<{ ok: boolean }>("/podcasts/listening/" + encodeURIComponent(podcastId), {
      method: "PUT",
      body: JSON.stringify({ position_seconds, duration_seconds, completed }),
    }),
  listeningHistory: () => request<{ history: Podcast[] }>("/podcasts/listening"),
};
