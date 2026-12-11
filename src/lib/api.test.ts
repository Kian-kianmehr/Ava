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
 it("stores the auth token and sends it to protected podcast endpoints", async () => {\n  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test/");\n  const fetchMock = vi.fn()\n    .mockResolvedValueOnce(new Response(JSON.stringify({ access_token: "test.jwt.token", user: { id: "u1", email: "a@example.com" } }), { status: 201 }))\n    .mockResolvedValueOnce(new Response(JSON.stringify({ podcasts: [] }), { status: 200 }));\n  vi.stubGlobal("fetch", fetchMock);\n  const { api, getAccessToken } = await import("./api");\n  await api.register("a@example.com", "password123");\n  expect(getAccessToken()).toBe("test.jwt.token");\n  await api.podcasts();\n  expect(fetchMock.mock.calls[1][1]?.headers).toBeInstanceOf(Headers);\n  expect((fetchMock.mock.calls[1][1]?.headers as Headers).get("Authorization")).toBe("Bearer test.jwt.token");\n  expect(fetchMock.mock.calls[1][0]).toBe("https://gateway.test/podcasts/projects");\n });\n it("surfaces Persian backend errors and marks 5xx retryable", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "سرویس موقتاً در دسترس نیست" }), { status: 503 })));
  const { api, ApiError } = await import("./api");
  const error = await api.voices().catch(e => e);
  expect(error).toBeInstanceOf(ApiError); expect(error.message).toBe("سرویس موقتاً در دسترس نیست"); expect(error.status).toBe(503); expect(error.retryable).toBe(true);
 });
});
