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
 it("surfaces Persian backend errors and marks 5xx retryable", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "سرویس موقتاً در دسترس نیست" }), { status: 503 })));
  const { api, ApiError } = await import("./api");
  const error = await api.voices().catch(e => e);
  expect(error).toBeInstanceOf(ApiError); expect(error.message).toBe("سرویس موقتاً در دسترس نیست"); expect(error.status).toBe(503); expect(error.retryable).toBe(true);
 });
});
