/// <reference types="vitest" />
// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from "vitest";
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.resetModules(); });
describe("Ava API client", () => {
 it("parses voice catalog JSON from Gateway", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ voices: [{ id: "fa-default", name: "آوا" }] }), { status: 200 })));
  const { api } = await import("./api");
  expect(await api.voices()).toEqual({ voices: [{ id: "fa-default", name: "آوا" }] });
  expect(fetch).toHaveBeenCalledWith("https://gateway.test/voices/catalog", expect.objectContaining({ headers: expect.any(Headers), signal: expect.any(AbortSignal) }));
 });
 it("stores the auth token and sends it to protected podcast endpoints", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test/");
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: "test.jwt.token", user: { id: "u1", email: "a@example.com" } }), { status: 201 }))
    .mockResolvedValueOnce(new Response(JSON.stringify({ podcasts: [] }), { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  const { api, getAccessToken } = await import("./api");
  await api.login("a@example.com", "password123");
  expect(getAccessToken()).toBe("test.jwt.token");
  await api.podcasts();
  expect(fetchMock.mock.calls[1][1]?.headers).toBeInstanceOf(Headers);
  expect((fetchMock.mock.calls[1][1]?.headers as Headers).get("Authorization")).toBe("Bearer test.jwt.token");
  expect(fetchMock.mock.calls[1][0]).toBe("https://gateway.test/podcasts/projects");
 });
 it("surfaces Persian backend errors and marks 5xx retryable", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "سرویس موقتاً در دسترس نیست" }), { status: 503 })));
  const { api, ApiError } = await import("./api");
  const error = await api.voices().catch(e => e);
  expect(error).toBeInstanceOf(ApiError); expect(error.message).toBe("سرویس موقتاً در دسترس نیست"); expect(error.status).toBe(503); expect(error.retryable).toBe(true);
 });
 it("shows a clear HTTP status when the host returns an HTML error page", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("<html><body>Service unavailable</body></html>", { status: 503, headers: { "content-type": "text/html" } })));
  const { api, ApiError } = await import("./api");
  const error = await api.register("Test User", "test@example.com", "password123").catch(e => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error.status).toBe(503);
  expect(error.message).toContain("HTTP 503");
  expect(error.message).not.toContain("<html>");
 });
 it("shows a short plain-text upstream error without exposing a long response", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Email provider rejected sender", { status: 503, headers: { "content-type": "text/plain" } })));
  const { api, ApiError } = await import("./api");
  const error = await api.register("Test User", "test@example.com", "password123").catch(e => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error.message).toBe("Email provider rejected sender");
  expect(error.status).toBe(503);
 });
});

it("reports successful non-JSON responses with a correlation ID and avoids retrying ambiguous POSTs", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  const fetchMock = vi.fn().mockResolvedValue(new Response("<html>Render proxy error</html>", { status: 200, headers: { "content-type": "text/html" } }));
  vi.stubGlobal("fetch", fetchMock);
  const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
  const { api, ApiError } = await import("./api");
  const error = await api.register("Test User", "test@example.com", "password123").catch(e => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error.category).toBe("unexpected_html");
  expect(error.retryable).toBe(false);
  expect(error.requestId).toBeTruthy();
  expect(error.message).toContain("پیش از ارسال مجدد وضعیت را بررسی کنید");
  expect((fetchMock.mock.calls[0][1]?.headers as Headers).get("X-Request-ID")).toBe(error.requestId);
  expect(warn).toHaveBeenCalledWith("[AVA_API_RESPONSE_PARSE]", expect.stringContaining(error.requestId));
});
it("accepts intentionally empty 204 responses", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(null, { status: 204 })));
  const { api } = await import("./api");
  await expect(api.deleteSource("source-1")).resolves.toBeUndefined();
});

it("parses a valid JSON guest session response with a UTF-8 BOM", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  const guest = { access_token: "header.payload.signature", expires_in: 21600, user: { id: "guest_test", guest: true } };
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("\\uFEFF" + JSON.stringify(guest) + "\\n", { status: 201, headers: { "content-type": "application/json" } })));
  const { api, getAccessToken } = await import("./api");
  await expect(api.guestSession()).resolves.toEqual(guest);
  expect(getAccessToken()).toBe(guest.access_token);
});
