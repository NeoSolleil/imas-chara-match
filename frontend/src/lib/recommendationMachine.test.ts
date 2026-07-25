import {
  INITIAL_STATE,
  reducer,
  type Action,
  type Failure,
  type RecommendationItem,
  type State,
} from "./recommendationMachine";

function item(overrides: Partial<RecommendationItem> = {}): RecommendationItem {
  return {
    character_id: "amami-haruka",
    display_name: "天海春香",
    rank: 1,
    similarity: 0.42,
    character_kind: "idol",
    ...overrides,
  };
}

const httpFailure: Failure = { kind: "http", status: 422 };

test("INITIAL_STATE は generation 0 の initial 状態である（@R-23）", () => {
  expect(INITIAL_STATE).toEqual({ status: "initial", generation: 0 });
});

test("SUBMIT は initial を loading に置換し generation を積む（@R-19）", () => {
  const next = reducer(INITIAL_STATE, { type: "SUBMIT", generation: 1 });
  expect(next).toEqual({ status: "loading", generation: 1 });
});

test("gen 一致の RESOLVED は loading を success に変え items を反映する（@R-21）", () => {
  const loading: State = { status: "loading", generation: 3 };
  const items = [item({ rank: 1 }), item({ character_id: "kisaragi-chihaya", rank: 2 })];
  const next = reducer(loading, { type: "RESOLVED", generation: 3, items });
  expect(next).toEqual({ status: "success", generation: 3, items });
});

test("gen 一致の REJECTED は loading を error に変え failure を反映する（@R-21）", () => {
  const loading: State = { status: "loading", generation: 3 };
  const next = reducer(loading, { type: "REJECTED", generation: 3, failure: httpFailure });
  expect(next).toEqual({ status: "error", generation: 3, failure: httpFailure });
});

test("gen 不一致の RESOLVED は現状態のまま破棄される（@R-22）", () => {
  const loading: State = { status: "loading", generation: 5 };
  const next = reducer(loading, { type: "RESOLVED", generation: 4, items: [item()] });
  expect(next).toBe(loading);
});

test("gen 不一致の REJECTED は現状態のまま破棄される（@R-22）", () => {
  const loading: State = { status: "loading", generation: 5 };
  const next = reducer(loading, { type: "REJECTED", generation: 4, failure: httpFailure });
  expect(next).toBe(loading);
});

test("再送で古い応答は無視され最新世代の応答のみ反映される（@R-22）", () => {
  const actions: Action[] = [
    { type: "SUBMIT", generation: 1 },
    { type: "SUBMIT", generation: 2 },
    { type: "RESOLVED", generation: 1, items: [item({ display_name: "古い結果" })] },
    { type: "RESOLVED", generation: 2, items: [item({ display_name: "最新結果" })] },
  ];
  const final = actions.reduce(reducer, INITIAL_STATE);
  expect(final).toEqual({
    status: "success",
    generation: 2,
    items: [item({ display_name: "最新結果" })],
  });
});

test("error から SUBMIT→RESOLVED で success へ遷移しエラーが消える（@R-24）", () => {
  const errorState: State = { status: "error", generation: 1, failure: httpFailure };
  const loading = reducer(errorState, { type: "SUBMIT", generation: 2 });
  const items = [item()];
  const success = reducer(loading, { type: "RESOLVED", generation: 2, items });
  expect(success).toEqual({ status: "success", generation: 2, items });
});

test("success から SUBMIT で前回の一覧を破棄して loading になる（@R-25）", () => {
  const success: State = { status: "success", generation: 1, items: [item()] };
  const next = reducer(success, { type: "SUBMIT", generation: 2 });
  expect(next).toEqual({ status: "loading", generation: 2 });
  expect(next).not.toHaveProperty("items");
});

test("error から SUBMIT で前回のエラーを破棄して loading になる（@R-25）", () => {
  const errorState: State = { status: "error", generation: 1, failure: httpFailure };
  const next = reducer(errorState, { type: "SUBMIT", generation: 2 });
  expect(next).toEqual({ status: "loading", generation: 2 });
  expect(next).not.toHaveProperty("failure");
});
