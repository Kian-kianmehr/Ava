/// <reference types="vitest" />\n// @vitest-environment jsdom\nimport { afterEach, describe, expect, it, vi } from "vitest";
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); vi.resetModules(); });
describe("Ava API client", () => {
 it("parses voice catalog JSON from Gateway", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ voices: [{ id: "fa-default", name: "آوا" }] }), { status: 200 })));
  const { api } = await import("./api");
  expect(await api.voices()).toEqual({ voices: [{ id: "fa-default", name: "آوا" }] });
  expect(fetch).toHaveBeenCalledWith("https://gateway.test/voices/catalog", expect.objectContaining({ method: undefined }));
 });
 it("surfaces Persian backend errors and marks 5xx retryable", async () => {
  vi.stubEnv("VITE_API_BASE_URL", "https://gateway.test");
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: "سرویس موقتاً در دسترس نیست" }), { status: 503 })));
  const { api, ApiError } = await import("./api");
  await expect(api.voices()).rejects.toMatchObject({ name: "ApiError", message: "سرویس موقتاً در دسترس نیست", status: 503, retryable: true });
 });
});
