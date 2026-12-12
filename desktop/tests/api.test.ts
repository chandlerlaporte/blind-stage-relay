import { afterEach, describe, expect, it, vi } from "vitest";

import { Api, ApiError } from "../frontend/services/api";

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn(async () => new Response(body === undefined ? "" : JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("Api client", () => {
  it("sends the per-launch token and JSON body", async () => {
    const f = mockFetch(200, { valid: true });
    await new Api("http://127.0.0.1:9", "tok").validate("8/8/8/8/8/8/8/8 w - - 0 1");
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("http://127.0.0.1:9/api/position/validate");
    expect((init.headers as Record<string, string>)["X-ChessVision-Token"]).toBe("tok");
    expect(JSON.parse(String(init.body))).toEqual({ fen: "8/8/8/8/8/8/8/8 w - - 0 1" });
  });

  it("turns a fair-play refusal into a blocked ApiError", async () => {
    mockFetch(403, { detail: { error: "blocked", allowed: false, reason_code: "live_game_lockout", message: "Live game detected." } });
    const err = await new Api("http://x", "t").analyze({ fen: "x", source: "manual" }).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.blocked).toBe(true);
    expect(err.message).toBe("Live game detected.");
    expect(err.detail.reason_code).toBe("live_game_lockout");
  });

  it("reports validation errors without marking them blocked", async () => {
    mockFetch(422, { detail: { error: "invalid_position", message: "No white king." } });
    const err = await new Api("http://x", "t").analyze({ fen: "x", source: "manual" }).catch((e) => e);
    expect(err.status).toBe(422);
    expect(err.blocked).toBe(false);
    expect(err.code).toBe("invalid_position");
  });

  it("reports an unreachable backend as a network error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("fetch failed"))));
    const err = await new Api("http://x", "t").status().catch((e) => e);
    expect(err.status).toBe(0);
    expect(err.code).toBe("network");
  });

  it("builds the WebSocket URL with the token", () => {
    expect(new Api("http://127.0.0.1:5000", "a b").wsUrl).toBe("ws://127.0.0.1:5000/api/ws?token=a%20b");
  });
});
