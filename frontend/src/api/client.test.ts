import { apiClient, ApiError, MALFORMED_STATUS } from "./client";

type FetchArgs = Parameters<typeof globalThis.fetch>;

/** fetch をモック差し替えする（api 層の中でのみ許される・§5.1）。 */
function stubFetch(impl: (...args: FetchArgs) => Promise<Response>): ReturnType<typeof vi.fn> {
  const fn = vi.fn(impl);
  vi.stubGlobal("fetch", fn);
  return fn;
}

/** テスト用の最小 Response（json() の解決値を差し込む）。 */
function jsonResponse(body: unknown, init: { ok: boolean; status: number }): Response {
  return {
    ok: init.ok,
    status: init.status,
    statusText: "",
    json: () => Promise.resolve(body),
  } as unknown as Response;
}

/** json() が破損して reject する Response。 */
function brokenBodyResponse(init: { ok: boolean; status: number }): Response {
  return {
    ok: init.ok,
    status: init.status,
    statusText: "",
    json: () => Promise.reject(new SyntaxError("Unexpected token")),
  } as unknown as Response;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

test("到達失敗（fetch が reject）を status 0 の ApiError に一元変換する（@R-16）", async () => {
  stubFetch(() => Promise.reject(new TypeError("Failed to fetch")));
  const err = await apiClient("/api/recommendations").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).status).toBe(0);
});

test("到達失敗は元例外を cause に保持する（開発者向け・@R-16）", async () => {
  const cause = new TypeError("boom");
  stubFetch(() => Promise.reject(cause));
  const err = await apiClient("/api/x").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).cause).toBe(cause);
});

test("非2xx は backend の {code,message} を読み status と code を ApiError に保持する（@R-18）", async () => {
  stubFetch(() =>
    Promise.resolve(
      jsonResponse(
        { code: "PREFERENCE_EMPTY", message: "preference must not be empty" },
        { ok: false, status: 422 },
      ),
    ),
  );
  const err = await apiClient("/api/recommendations", { method: "POST" }).catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).status).toBe(422);
  // code は保持のみ（画面には出さない＝describeFailure が固定日本語を出す）
  expect((err as ApiError).code).toBe("PREFERENCE_EMPTY");
});

test("非2xx でエラー本文が JSON でなくても status で分類し code は付けない（@R-18）", async () => {
  stubFetch(() => Promise.resolve(brokenBodyResponse({ ok: false, status: 503 })));
  const err = await apiClient("/api/x").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).status).toBe(503);
  expect((err as ApiError).code).toBeUndefined();
});

test("200 でも本文の JSON パースに失敗したら MALFORMED の ApiError に落とす（@R-17）", async () => {
  stubFetch(() => Promise.resolve(brokenBodyResponse({ ok: true, status: 200 })));
  const err = await apiClient("/api/x").catch((e: unknown) => e);
  expect(err).toBeInstanceOf(ApiError);
  expect((err as ApiError).status).toBe(MALFORMED_STATUS);
});

test("200 の正常応答は本文を型引数の値として返す", async () => {
  const body = { items: [{ character_id: "amami-haruka" }] };
  stubFetch(() => Promise.resolve(jsonResponse(body, { ok: true, status: 200 })));
  await expect(apiClient<typeof body>("/api/x")).resolves.toEqual(body);
});

test("BASE_URL 空で相対パスを叩き POST の method/body/Content-Type を fetch に渡す（@R-1）", async () => {
  const fn = stubFetch(() =>
    Promise.resolve(jsonResponse({ items: [] }, { ok: true, status: 200 })),
  );
  const rawBody = JSON.stringify({ preference: "夢を追う子" });
  await apiClient("/api/recommendations", { method: "POST", body: rawBody });

  expect(fn).toHaveBeenCalledTimes(1);
  const [url, init] = fn.mock.calls[0] as FetchArgs;
  expect(url).toBe("/api/recommendations");
  expect(init?.method).toBe("POST");
  // body は client が加工せず素通しする（生値送信の土台）
  expect(init?.body).toBe(rawBody);
  const headers = init?.headers as Record<string, string>;
  expect(headers["Content-Type"]).toBe("application/json");
});
