import { describeFailure } from "./errorMessage";
import { type Failure } from "./recommendationMachine";

test("422 は入力起因として入力欄近く（inline）に日本語案内を出す（@R-12）", () => {
  const d = describeFailure({ kind: "http", status: 422 });
  expect(d.placement).toBe("inline");
  expect(d.category).toBe("input");
  expect(d.message).toMatch(/入力/);
});

test("503 は一時的に利用できない旨を全体に出す（@R-13）", () => {
  const d = describeFailure({ kind: "http", status: 503 });
  expect(d.placement).toBe("global");
  expect(d.category).toBe("unavailable");
  expect(d.message).toMatch(/利用できません/);
});

test("504 はタイムアウトの旨を全体に出す（@R-14）", () => {
  const d = describeFailure({ kind: "http", status: 504 });
  expect(d.placement).toBe("global");
  expect(d.category).toBe("timeout");
  expect(d.message).toMatch(/時間内に応答/);
});

test("500 は想定外エラーの汎用日本語を全体に出す（@R-15）", () => {
  const d = describeFailure({ kind: "http", status: 500 });
  expect(d.placement).toBe("global");
  expect(d.category).toBe("unexpected");
  expect(d.message).toMatch(/想定外/);
});

test("未分類の http status（例 418）も想定外の汎用文言に落ちる（@R-15）", () => {
  const d = describeFailure({ kind: "http", status: 418 });
  expect(d.category).toBe("unexpected");
  expect(d.message).toMatch(/想定外/);
});

test("通信断（network）は http エラーと別文言で通信失敗を伝える（@R-16）", () => {
  const network = describeFailure({ kind: "network" });
  const http500 = describeFailure({ kind: "http", status: 500 });
  expect(network.category).toBe("network");
  expect(network.message).toMatch(/通信/);
  expect(network.message).not.toBe(http500.message);
});

test("破損レスポンス（malformed）は 500 と同じ汎用文言に落ちる（@R-17）", () => {
  const malformed = describeFailure({ kind: "malformed" });
  const http500 = describeFailure({ kind: "http", status: 500 });
  expect(malformed.category).toBe("unexpected");
  expect(malformed.message).toBe(http500.message);
});

test("いずれの分岐も固定日本語のみで英数字の code を含まない（@R-18）", () => {
  const failures: Failure[] = [
    { kind: "http", status: 422 },
    { kind: "http", status: 503 },
    { kind: "http", status: 504 },
    { kind: "http", status: 500 },
    { kind: "malformed" },
    { kind: "network" },
  ];
  for (const f of failures) {
    const { message } = describeFailure(f);
    expect(message).not.toMatch(/[A-Za-z]/);
    expect(message).not.toMatch(/[0-9]/);
  }
});
