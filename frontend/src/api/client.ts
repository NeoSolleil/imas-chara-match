/**
 * backend 呼び出しの共通クライアント（§5.1）。
 * `fetch` はこのファイルの1箇所のみ（profile `forbidden_patterns.outside_api_dir`・
 * depcruise の api 集約）。HTTP 非2xx・到達失敗・本文破損を単一の `ApiError` に一元変換する。
 */

/** 本文破損（200 だが JSON パース不能・items 欠落）を表す擬似ステータス（R-17）。 */
export const MALFORMED_STATUS = -1;

/**
 * backend 呼び出しの失敗を表す単一エラー型。
 * - `status`: HTTP ステータス。到達失敗は 0（R-16）、本文破損は `MALFORMED_STATUS`（R-17）。
 * - `code`: backend の `ErrorCode`（開発者向けに保持のみ・画面には出さない＝R-18）。
 * - `cause`: 元例外（`Error.cause`）。
 */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code?: string,
    options?: { cause?: unknown },
  ) {
    super(
      code === undefined
        ? `ApiError(status=${status})`
        : `ApiError(status=${status}, code=${code})`,
      options,
    );
    this.name = "ApiError";
  }
}

// 空＝相対パス（dev は Vite proxy 経由・本番は同一オリジン。§8・D7）。
const BASE_URL: string = import.meta.env.VITE_API_BASE_URL ?? "";

/** backend のエラー本文 `{ code, message }` から安全に `code` を取り出す（無ければ undefined）。 */
function extractErrorCode(body: unknown): string | undefined {
  if (typeof body === "object" && body !== null && "code" in body) {
    const code = (body as { code: unknown }).code;
    if (typeof code === "string") return code;
  }
  return undefined;
}

/**
 * HTTP エラー・ネットワーク例外・本文破損を `ApiError` に一元変換する。
 * @typeParam T 呼び出し側が期待する応答本文の型（本文検証は呼び出し側で `unknown`＋絞り込み）。
 */
export async function apiClient<T>(endpoint: string, options?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE_URL}${endpoint}`, {
      ...options,
      headers: { "Content-Type": "application/json", ...options?.headers },
    });
  } catch (cause) {
    // 到達失敗・ネットワーク断（R-16）
    throw new ApiError(0, undefined, { cause });
  }

  if (!res.ok) {
    // backend の {code,message} を読み status と code を保持（R-12〜15・R-18）。
    // エラー本文が JSON でなくても status で分類できるので握る。
    let code: string | undefined;
    try {
      code = extractErrorCode(await res.json());
    } catch {
      code = undefined;
    }
    throw new ApiError(res.status, code);
  }

  try {
    return (await res.json()) as T;
  } catch (cause) {
    // 200 だが本文破損（R-17）
    throw new ApiError(MALFORMED_STATUS, undefined, { cause });
  }
}
