import { apiClient, ApiError, MALFORMED_STATUS } from "./client";
import {
  isRecommendationResponse,
  postRecommendation,
  toFailure,
  type RecommendationResponse,
} from "./recommendations";

// apiClient のみモック化し、ApiError / MALFORMED_STATUS は実体を使う
// （postRecommendation が投げる ApiError の instanceof / status を実挙動で検証するため）。
vi.mock("./client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./client")>();
  return { ...actual, apiClient: vi.fn() };
});

const mockedApiClient = vi.mocked(apiClient);

function validResponse(): RecommendationResponse {
  return {
    items: [
      {
        character_id: "amami-haruka",
        display_name: "天海春香",
        rank: 1,
        similarity: 0.42,
        character_kind: "idol",
      },
      {
        character_id: "producer",
        display_name: "プロデューサー",
        rank: 2,
        similarity: -0.01,
        character_kind: "producer",
      },
    ],
  };
}

/** postRecommendation が最後に apiClient へ渡した body を JSON パースして返す。 */
function sentPreference(): unknown {
  const init = mockedApiClient.mock.calls[0]?.[1];
  return JSON.parse(String(init?.body)).preference;
}

beforeEach(() => {
  mockedApiClient.mockReset();
});

// --- postRecommendation：生値送信（trim / 正規化しない・R-1・R-4） ---

test("前後空白付きの入力を trim せず生値のまま {preference} に載せて送信する（@R-4）", async () => {
  mockedApiClient.mockResolvedValue(validResponse());
  const raw = "  夢を追いかける熱い子  ";
  await postRecommendation(raw);

  expect(mockedApiClient).toHaveBeenCalledTimes(1);
  const [endpoint, init] = mockedApiClient.mock.calls[0];
  expect(endpoint).toBe("/api/recommendations");
  expect(init?.method).toBe("POST");
  const body: unknown = JSON.parse(String(init?.body));
  expect(body).toEqual({ preference: raw }); // trim も正規化もされない
});

test("不可視文字（ゼロ幅・全角空白）だけの入力も判定せずそのまま送信する（@R-1・@R-4）", async () => {
  mockedApiClient.mockResolvedValue(validResponse());
  const raw = "​　"; // zero-width space + 全角スペース
  await postRecommendation(raw);
  expect(sentPreference()).toBe(raw);
});

test("正常な応答は絞り込みを通してそのまま返す（@R-1）", async () => {
  const res = validResponse();
  mockedApiClient.mockResolvedValue(res);
  await expect(postRecommendation("好きなキャラ")).resolves.toEqual(res);
});

// --- postRecommendation：破損レスポンスは MALFORMED に落とす（R-17） ---

const brokenPayloads: ReadonlyArray<readonly [string, unknown]> = [
  ["items が欠落", {}],
  ["items が配列でない", { items: "x" }],
  [
    "要素が character_id を欠く",
    { items: [{ display_name: "n", rank: 1, similarity: 0.1, character_kind: "idol" }] },
  ],
  [
    "rank が数値でない",
    {
      items: [
        {
          character_id: "a",
          display_name: "n",
          rank: "1",
          similarity: 0.1,
          character_kind: "idol",
        },
      ],
    },
  ],
  [
    "similarity が数値でない",
    {
      items: [
        {
          character_id: "a",
          display_name: "n",
          rank: 1,
          similarity: "0.1",
          character_kind: "idol",
        },
      ],
    },
  ],
  [
    "character_kind が union 外",
    {
      items: [
        { character_id: "a", display_name: "n", rank: 1, similarity: 0.1, character_kind: "pro" },
      ],
    },
  ],
];

test.each(brokenPayloads)(
  "破損レスポンス（%s）は握りつぶさず ApiError(MALFORMED) を投げる（@R-17）",
  async (_label, payload) => {
    mockedApiClient.mockResolvedValue(payload);
    const err = await postRecommendation("好き").catch((e: unknown) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect((err as ApiError).status).toBe(MALFORMED_STATUS);
  },
);

// --- isRecommendationResponse：甘くない絞り込み（K-UI-5・R-17） ---

describe("isRecommendationResponse は破損を厳密に弾く（@R-17・K-UI-5）", () => {
  test("5項目そろった要素の配列は true", () => {
    expect(isRecommendationResponse(validResponse())).toBe(true);
  });

  test("空配列も構造として妥当なので true", () => {
    expect(isRecommendationResponse({ items: [] })).toBe(true);
  });

  const nonResponses: readonly unknown[] = [
    null,
    undefined,
    42,
    "x",
    {},
    { items: null },
    { items: {} },
    { items: "list" },
  ];
  test.each(nonResponses)("items が配列でない値 %o は false", (raw) => {
    expect(isRecommendationResponse(raw)).toBe(false);
  });

  test("display_name が文字列でない要素は false", () => {
    expect(
      isRecommendationResponse({
        items: [
          { character_id: "a", display_name: 1, rank: 1, similarity: 0.1, character_kind: "idol" },
        ],
      }),
    ).toBe(false);
  });

  test("character_kind が 'idol' | 'producer' 以外なら false", () => {
    expect(
      isRecommendationResponse({
        items: [
          { character_id: "a", display_name: "n", rank: 1, similarity: 0.1, character_kind: "npc" },
        ],
      }),
    ).toBe(false);
  });
});

// --- toFailure：全分岐（R-16・R-17・R-12〜15） ---

describe("toFailure は例外を Failure に翻訳する", () => {
  test("status 0 の ApiError は network（backend エラーと区別・@R-16）", () => {
    expect(toFailure(new ApiError(0))).toEqual({ kind: "network" });
  });

  test("MALFORMED の ApiError は malformed（@R-17）", () => {
    expect(toFailure(new ApiError(MALFORMED_STATUS))).toEqual({ kind: "malformed" });
  });

  test.each([422, 500, 503, 504])(
    "その他の HTTP status %i は {http, status}（@R-12〜15）",
    (status) => {
      expect(toFailure(new ApiError(status))).toEqual({ kind: "http", status });
    },
  );

  test("ApiError 以外の未知例外は握りつぶさず安全側 malformed に倒す", () => {
    expect(toFailure(new Error("unexpected"))).toEqual({ kind: "malformed" });
    expect(toFailure("weird")).toEqual({ kind: "malformed" });
    expect(toFailure(undefined)).toEqual({ kind: "malformed" });
  });
});
