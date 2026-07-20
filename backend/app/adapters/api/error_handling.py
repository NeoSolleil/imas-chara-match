"""失敗の HTTP への写像と、エラー本文の唯一の生成箇所（design.md §5.4・§5.5）。

**このモジュールがエラー本文を作る唯一の場所である。** R-15／R-27 の「内部情報を漏らさない」
は、注意深さではなく**生成箇所が1つしかないこと**で担保する。ここを読めば、外へ出る文字列が
`ErrorCode` の値と `DomainError` の固定テンプレートだけであることが確認できる。

- `HTTPException` は使わない。`detail` でラップされ、形が §5.4 から外れるためである。
  `DomainError` 専用ハンドラが `JSONResponse` を**直接**返す。
- `RequestValidationError`（Pydantic の検証失敗）も**同じ形**へ写像する（G6）。
  FastAPI 既定の `detail` は**入力値をそのまま含む**ため、そのまま返してはならない。
"""

from typing import Final

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.adapters.schemas.recommendation import ErrorResponse
from app.domain.errors import DomainError, ErrorCode

# design.md §5.5 の写像表。**本表と design.md を一致させる**（網羅性はテストが検証する）。
#
# 判断の骨子:
# - 入力の拒否（正規化後に空／201文字以上）は **422**。呼び出し側が入力を直せば解決する。
# - 候補データの不備とモデル障害は **503**（G2）。リクエストは正しく、サーバ側の資源が
#   使用不能な状態にある。呼び出し側の正しい行動は「時間をおいて再試行」であり、
#   400 系だと「入力が悪い」と誤って伝わる。
# - 推論のタイムアウトは **504**（R-28）。
# - `SIMILARITY_OUT_OF_RANGE` は計算式のバグで、到達しないはずの **500**。
ERROR_CODE_TO_STATUS: Final[dict[ErrorCode, int]] = {
    ErrorCode.PREFERENCE_EMPTY: 422,
    ErrorCode.PREFERENCE_TOO_LONG: 422,
    ErrorCode.EMBEDDING_MODEL_ID_MISMATCH: 503,
    ErrorCode.EMBEDDING_DIMENSION_MISMATCH: 503,
    ErrorCode.EMBEDDING_ZERO_NORM: 503,
    ErrorCode.EMBEDDING_INDEX_EMPTY: 503,
    ErrorCode.EMBEDDING_INDEX_UNAVAILABLE: 503,
    ErrorCode.CHARACTER_CATALOG_UNAVAILABLE: 503,
    ErrorCode.CHARACTER_ID_SET_MISMATCH: 503,
    ErrorCode.CHARACTER_COUNT_MISMATCH: 503,
    ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY: 503,
    ErrorCode.EMBEDDING_MODEL_UNAVAILABLE: 503,
    ErrorCode.EMBEDDER_TIMEOUT: 504,
    ErrorCode.SIMILARITY_OUT_OF_RANGE: 500,
}

# 写像表に無い `ErrorCode` は 500（§5.5 の最終行）。写像漏れを 200 系で隠さない。
UNMAPPED_ERROR_STATUS: Final = 500

# リクエスト本文が `RecommendRequest` の形を満たさない場合（型不正・キー欠落・
# `extra="forbid"` 違反・粗い上限 10,000 文字の超過）。
#
# **`ErrorCode` を流用しない。** これはドメインの失敗ではなく「本文が DTO の形をしていない」
# であり、`PREFERENCE_TOO_LONG` 等を当てると余分なキーやキー欠落まで「長すぎる」と
# 偽って伝えることになる。形（`{code, message}`）だけを揃える（§5.4・G6）。
REQUEST_VALIDATION_CODE: Final = "REQUEST_INVALID"
REQUEST_VALIDATION_MESSAGE: Final = "request body is not a valid recommendation request"
REQUEST_VALIDATION_STATUS: Final = 422


def status_for(code: ErrorCode) -> int:
    """`ErrorCode` に対応する HTTP ステータスを返す。未登録は 500。"""
    return ERROR_CODE_TO_STATUS.get(code, UNMAPPED_ERROR_STATUS)


def _error_response(code: str, message: str, status_code: int) -> JSONResponse:
    """エラー本文を組み立てる唯一の関数。ここ以外で本文を作らない。"""
    body = ErrorResponse(code=code, message=message)
    return JSONResponse(status_code=status_code, content=body.model_dump())


async def handle_domain_error(request: Request, exc: Exception) -> JSONResponse:
    """`DomainError` を §5.5 の写像表どおりのステータス＋§5.4 の形で返す。"""
    if not isinstance(exc, DomainError):  # 登録誤りに気づくための防御（到達しない）。
        raise exc
    return _error_response(exc.code.value, exc.message, status_for(exc.code))


async def handle_request_validation_error(request: Request, exc: Exception) -> JSONResponse:
    """本文の検証失敗を、ドメインの失敗と**同じ形**で返す（G6）。

    `exc` の中身（`errors()`）は入力値を含むため、**一切参照せず固定文言を返す**（R-15）。
    """
    if not isinstance(exc, RequestValidationError):  # 同上。
        raise exc
    return _error_response(
        REQUEST_VALIDATION_CODE, REQUEST_VALIDATION_MESSAGE, REQUEST_VALIDATION_STATUS
    )


def register_error_handlers(app: FastAPI) -> None:
    """アプリに例外ハンドラを登録する（呼び出しは composition root）。"""
    app.add_exception_handler(DomainError, handle_domain_error)
    app.add_exception_handler(RequestValidationError, handle_request_validation_error)
