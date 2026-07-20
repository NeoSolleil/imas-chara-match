"""T15: `adapters/api/error_handling.py` の単体テスト（design.md §5.4・§5.5）。

**写像表と design.md §5.5 の突き合わせはここではしない。** それは
`tests/test_spec_conformance.py` が design.md を直接パースして行う。ここに表を書き写すと、
design.md を正しく更新したときに2箇所を直す義務が生まれ、片方を忘れると
「実装は正しいのに赤」になる。ここが持つのは**実装内部の不変条件**（全 `ErrorCode` が
登録されている・未登録は 500・データ不備は 503）だけである。

あわせて「エラー本文の生成箇所が1つである」ことの帰結——`detail` でラップされない・
入力本文を反射しない——も固定する（R-15・R-27）。
"""

from http import HTTPStatus
from typing import Any, cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from app.adapters.api.error_handling import (
    ERROR_CODE_TO_STATUS,
    REQUEST_VALIDATION_CODE,
    UNMAPPED_ERROR_STATUS,
    register_error_handlers,
    status_for,
)
from app.adapters.schemas.recommendation import RecommendRequest
from app.domain.errors import DomainError, ErrorCode

# 「一意の目印」。これがレスポンスに現れたら入力を反射していることになる（R-15）。
_MARKER = "ヒミツノメジルシ"


def _client(code: ErrorCode) -> TestClient:
    """指定した `ErrorCode` を送出するだけの最小アプリを立てる。"""
    app = FastAPI()
    register_error_handlers(app)

    def boom(_: RecommendRequest) -> dict[str, str]:
        raise DomainError(code)

    app.post("/boom")(boom)
    return TestClient(app)


def _body(response: Response) -> dict[str, Any]:
    return cast(dict[str, Any], response.json())


# --- 写像表そのもの（§5.5） --------------------------------------------------------------


def test_写像表_全てのErrorCodeが登録されている() -> None:
    """網羅性。新しい `ErrorCode` を足して写像を忘れたら、ここで気づく。"""
    assert set(ERROR_CODE_TO_STATUS) == set(ErrorCode)


def test_写像表_未登録のコードは500になる() -> None:
    unknown = cast(ErrorCode, "NOT_A_REGISTERED_CODE")

    assert status_for(unknown) == UNMAPPED_ERROR_STATUS
    assert UNMAPPED_ERROR_STATUS == HTTPStatus.INTERNAL_SERVER_ERROR


def test_写像表_データ不備は全て503である() -> None:
    """G2 の決定。入力を直しても解決しない失敗は 5xx で伝える。"""
    data_failures = [code for code in ErrorCode if code.name.startswith("CHARACTER_")]

    assert data_failures
    assert all(status_for(code) == 503 for code in data_failures)


# --- DomainError ハンドラ（§5.4） --------------------------------------------------------


def test_ハンドラ_DomainErrorが写像表どおりのステータスで返る() -> None:
    response = _client(ErrorCode.EMBEDDER_TIMEOUT).post("/boom", json={"preference": "元気な子"})

    assert response.status_code == 504


def test_ハンドラ_本文がcodeとmessageのフラットな形である() -> None:
    """`HTTPException` を使わないため `detail` でラップされない。"""
    response = _client(ErrorCode.PREFERENCE_EMPTY).post("/boom", json={"preference": "  "})

    assert set(_body(response)) == {"code", "message"}
    assert _body(response)["code"] == "PREFERENCE_EMPTY"


def test_ハンドラ_messageは固定テンプレート由来である() -> None:
    response = _client(ErrorCode.PREFERENCE_TOO_LONG).post("/boom", json={"preference": "あ"})

    assert _body(response)["message"] == DomainError(ErrorCode.PREFERENCE_TOO_LONG).message


def test_ハンドラ_失敗本文に好み入力が反射されない() -> None:
    """R-15: 入力本文を含む文字列をエラー応答に載せない。"""
    response = _client(ErrorCode.EMBEDDING_MODEL_UNAVAILABLE).post(
        "/boom", json={"preference": _MARKER}
    )

    assert _MARKER not in response.text


# --- RequestValidationError（G6・§5.2） -------------------------------------------------


def test_検証エラー_同一のエラー形式へ写像される() -> None:
    response = _client(ErrorCode.PREFERENCE_EMPTY).post("/boom", json={"preference": 123})

    assert response.status_code == 422
    assert set(_body(response)) == {"code", "message"}
    assert _body(response)["code"] == REQUEST_VALIDATION_CODE


def test_検証エラー_粗い上限超過も同一のエラー形式になる() -> None:
    response = _client(ErrorCode.PREFERENCE_EMPTY).post("/boom", json={"preference": "あ" * 10_001})

    assert response.status_code == 422
    assert set(_body(response)) == {"code", "message"}


def test_検証エラー_余分なキーも同一のエラー形式になる() -> None:
    response = _client(ErrorCode.PREFERENCE_EMPTY).post(
        "/boom", json={"preference": "元気な子", "limit": 5}
    )

    assert response.status_code == 422
    assert set(_body(response)) == {"code", "message"}


def test_検証エラー_本文に入力が反射されない() -> None:
    """FastAPI 既定の `detail` は入力値をそのまま含む。それを外へ出さない（R-15）。"""
    response = _client(ErrorCode.PREFERENCE_EMPTY).post(
        "/boom", json={"preference": _MARKER, "limit": 5}
    )

    assert _MARKER not in response.text
    assert "detail" not in response.text
