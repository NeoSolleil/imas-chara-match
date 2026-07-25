import { type Failure } from "./recommendationMachine";

/** エラーの種別。文言・配置はここから決まる（R-12〜R-17）。 */
export type ErrorCategory =
  | "input" // 入力起因（422）
  | "unavailable" // 一時的に利用不可（503）
  | "timeout" // タイムアウト（504）
  | "unexpected" // 想定外（500・その他 http・本文破損）
  | "network"; // 通信断

/** エラー案内の配置。422 のみ入力欄近く（inline）、他は全体（global）（R-12）。 */
export type Placement = "inline" | "global";

export type FailureDescription = {
  category: ErrorCategory;
  message: string;
  placement: Placement;
};

// 固定日本語のみ（R-18: backend の code・英語 message・stack を一切含めない）。
const INPUT_MESSAGE = "入力内容をご確認のうえ、書き直してから再度お試しください。";
const UNAVAILABLE_MESSAGE = "ただいま利用できません。時間をおいて再度お試しください。";
const TIMEOUT_MESSAGE = "時間内に応答がありませんでした。再度お試しください。";
const UNEXPECTED_MESSAGE = "想定外のエラーが発生しました。しばらくしてから再度お試しください。";
const NETWORK_MESSAGE = "通信に失敗しました。接続をご確認のうえ再度お試しください。";

/**
 * Failure を固定日本語の案内（種別・文言・配置）へ翻訳する純関数（R-12〜R-18）。
 * 入力は `Failure` 値のみで、backend の内部詳細は受け取らない・出さない（R-18）。
 * malformed は 500 と同じ汎用文言に落とす（R-17）。network は http と別文言（R-16）。
 */
export function describeFailure(failure: Failure): FailureDescription {
  switch (failure.kind) {
    case "network":
      return { category: "network", message: NETWORK_MESSAGE, placement: "global" };
    case "malformed":
      return { category: "unexpected", message: UNEXPECTED_MESSAGE, placement: "global" };
    case "http":
      return describeHttp(failure.status);
    default: {
      const exhaustive: never = failure;
      return exhaustive;
    }
  }
}

function describeHttp(status: number): FailureDescription {
  switch (status) {
    case 422:
      return { category: "input", message: INPUT_MESSAGE, placement: "inline" };
    case 503:
      return { category: "unavailable", message: UNAVAILABLE_MESSAGE, placement: "global" };
    case 504:
      return { category: "timeout", message: TIMEOUT_MESSAGE, placement: "global" };
    default:
      // 500・その他すべての status は想定外の汎用文言（R-15）。
      return { category: "unexpected", message: UNEXPECTED_MESSAGE, placement: "global" };
  }
}
