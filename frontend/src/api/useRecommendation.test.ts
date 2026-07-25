import { act, renderHook } from "@testing-library/react";

import { ApiError, MALFORMED_STATUS } from "./client";
import type { RecommendationResponse } from "./recommendations";
import { postRecommendation } from "./recommendations";
import { useRecommendation } from "./useRecommendation";

// postRecommendation のみ差し替える。toFailure は実体を使い、ApiError→Failure の翻訳を
// 実挙動で検証する（フックが world→Action へ薄く翻訳するだけであることを確かめる）。
vi.mock("./recommendations", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./recommendations")>();
  return { ...actual, postRecommendation: vi.fn() };
});

const mockedPost = vi.mocked(postRecommendation);

function response(name: string): RecommendationResponse {
  return {
    items: [
      {
        character_id: name,
        display_name: name,
        rank: 1,
        similarity: 0.4,
        character_kind: "idol",
      },
    ],
  };
}

/** 解決タイミングを外部から制御するための遅延プロミス（stale 破棄の順序検証に使う）。 */
function deferred<T>(): {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
} {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  mockedPost.mockReset();
});

test("初期状態は initial（@R-23 の下層）", () => {
  const { result } = renderHook(() => useRecommendation());
  expect(result.current.state).toEqual({ status: "initial", generation: 0 });
});

test("送信して解決すると success になり items が反映される（@R-1）", async () => {
  mockedPost.mockResolvedValue(response("天海春香"));
  const { result } = renderHook(() => useRecommendation());

  await act(async () => {
    result.current.submit("努力家で芯が強い子");
  });

  expect(mockedPost).toHaveBeenCalledWith("努力家で芯が強い子");
  expect(result.current.state).toMatchObject({ status: "success" });
  if (result.current.state.status !== "success") throw new Error("unreachable");
  expect(result.current.state.items).toEqual(response("天海春香").items);
});

test("送信直後はローディングで、応答を受け取ると解消する（@R-21・@R-19 の下層）", async () => {
  const d = deferred<RecommendationResponse>();
  mockedPost.mockReturnValue(d.promise);
  const { result } = renderHook(() => useRecommendation());

  act(() => {
    result.current.submit("x");
  });
  expect(result.current.state.status).toBe("loading");

  await act(async () => {
    d.resolve(response("a"));
  });
  expect(result.current.state.status).toBe("success");
});

test("到達失敗（ApiError status 0）は network の error に落ちる（@R-16）", async () => {
  mockedPost.mockRejectedValue(new ApiError(0));
  const { result } = renderHook(() => useRecommendation());

  await act(async () => {
    result.current.submit("x");
  });

  expect(result.current.state).toEqual({
    status: "error",
    generation: 1,
    failure: { kind: "network" },
  });
});

test("本文破損（ApiError MALFORMED）は握りつぶさず malformed の error に落ちる（@R-17）", async () => {
  mockedPost.mockRejectedValue(new ApiError(MALFORMED_STATUS));
  const { result } = renderHook(() => useRecommendation());

  await act(async () => {
    result.current.submit("x");
  });

  expect(result.current.state).toMatchObject({ status: "error", failure: { kind: "malformed" } });
});

test("応答前に再送すると、先発の古い応答は最新の結果を上書きしない（@R-22）", async () => {
  const d1 = deferred<RecommendationResponse>();
  const d2 = deferred<RecommendationResponse>();
  mockedPost.mockReturnValueOnce(d1.promise).mockReturnValueOnce(d2.promise);
  const { result } = renderHook(() => useRecommendation());

  act(() => {
    result.current.submit("g1"); // generation 1
  });
  act(() => {
    result.current.submit("g2"); // generation 2
  });

  // フックは薄く抑止しない：両リクエストが発行される（抑止は page の責務・@R-20）。
  expect(mockedPost).toHaveBeenCalledTimes(2);

  // 後発 g2 を先に解決 → 最新として反映。
  await act(async () => {
    d2.resolve(response("最新"));
  });
  expect(result.current.state).toMatchObject({ status: "success" });
  if (result.current.state.status !== "success") throw new Error("unreachable");
  expect(result.current.state.items[0].display_name).toBe("最新");

  // 先発 g1 が後から解決しても、世代不一致で破棄され上書きしない。
  await act(async () => {
    d1.resolve(response("古い"));
  });
  if (result.current.state.status !== "success") throw new Error("unreachable");
  expect(result.current.state.items[0].display_name).toBe("最新");
});

test("エラー状態から再送して解決すると success へ切り替わる（@R-24）", async () => {
  mockedPost.mockRejectedValueOnce(new ApiError(500)).mockResolvedValueOnce(response("成功"));
  const { result } = renderHook(() => useRecommendation());

  await act(async () => {
    result.current.submit("x");
  });
  expect(result.current.state.status).toBe("error");

  await act(async () => {
    result.current.submit("y");
  });
  expect(result.current.state.status).toBe("success");
});

test("連続 submit で世代が進み、前回のエラーが新しい結果に置き換わる（@R-25）", async () => {
  mockedPost.mockRejectedValueOnce(new ApiError(503)).mockResolvedValueOnce(response("新結果"));
  const { result } = renderHook(() => useRecommendation());

  await act(async () => {
    result.current.submit("x");
  });
  expect(result.current.state).toMatchObject({ status: "error", failure: { kind: "http" } });

  await act(async () => {
    result.current.submit("y");
  });
  expect(result.current.state.status).toBe("success");
});
