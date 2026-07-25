"""T16: `adapters/api/recommendations.py` の単体テスト（design.md §5.1・§7.3）。

ここでは **HTTP 境界の振る舞い**だけを見る。推薦の中身（並び順・件数の正しさ）は domain の
単体テストが担保しており、受け入れシナリオの束ねは T22 以降で行う（tasks.md §0.3）。
したがって本モジュールに `@scenario` バインドは書かない。

**実時間を待たない**（KT6）: タイムアウトは設定値を短く注入し、`FakeEmbedder` の遅延も
短く保つ。5秒の既定値をテストで待つことはしない。
"""

from collections.abc import Callable, Iterator
from concurrent.futures import Executor, ThreadPoolExecutor
from typing import Any, cast

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response

from app.adapters.api import recommendations as recommendations_module
from app.adapters.api.error_handling import register_error_handlers
from app.adapters.api.recommendations import (
    RECOMMENDATIONS_PATH,
    get_inference_executor,
    get_inference_timeout_seconds,
    get_recommend_usecase,
    router,
)
from app.application.recommend_characters import RecommendCharactersUseCase
from app.domain.errors import DomainError, ErrorCode
from tests.support.candidates import DEFAULT_CHARACTER_COUNT
from tests.support.doubles import FakeCandidatesProvider, FakeEmbedder

# 応答が遅くなるフェイクの遅延と、注入するタイムアウト値。
# 「遅延 > タイムアウト」でありさえすればよく、実時間は 0.3 秒未満に収める。
_SLOW_DELAY_SECONDS = 0.30
_SHORT_TIMEOUT_SECONDS = 0.02
_GENEROUS_TIMEOUT_SECONDS = 5.0

_EXPECTED_ITEM_KEYS = {"character_id", "display_name", "rank", "similarity", "character_kind"}


@pytest.fixture
def executor() -> Iterator[Executor]:
    """テストごとに作り直す推論用エグゼキュータ（KT6）。所有者は常に呼び出し側である。"""
    pool = ThreadPoolExecutor(max_workers=1)
    yield pool
    pool.shutdown(wait=False)


def _build_client(
    executor: Executor,
    *,
    embedder: FakeEmbedder | None = None,
    provider: FakeCandidatesProvider | None = None,
    timeout_seconds: float = _GENEROUS_TIMEOUT_SECONDS,
) -> TestClient:
    """`dependency_overrides` で供給点を差し替えたクライアントを作る。

    ここが `main.py`（T22）の結線の縮小版になっている。
    """
    usecase = RecommendCharactersUseCase(
        embedder=embedder or FakeEmbedder(),
        candidates_provider=provider or FakeCandidatesProvider(),
    )
    app = FastAPI()
    register_error_handlers(app)
    app.include_router(router)
    app.dependency_overrides[get_recommend_usecase] = lambda: usecase
    app.dependency_overrides[get_inference_executor] = lambda: executor
    app.dependency_overrides[get_inference_timeout_seconds] = lambda: timeout_seconds
    return TestClient(app)


def _body(response: Response) -> dict[str, Any]:
    return cast(dict[str, Any], response.json())


def _post(client: TestClient, preference: str) -> Response:
    return client.post(RECOMMENDATIONS_PATH, json={"preference": preference})


# --- エンドポイントの形（§5.1） ----------------------------------------------------------


def test_エンドポイントのパスが正しい() -> None:
    assert RECOMMENDATIONS_PATH == "/api/recommendations"


def test_好み入力はGETのクエリ文字列では受け付けない(executor: Executor) -> None:
    """好み入力を URL に載せない（§5.1）。POST のみを公開する。"""
    response = _build_client(executor).get(RECOMMENDATIONS_PATH, params={"preference": "元気な子"})

    assert response.status_code == 405


# --- 正常系 ------------------------------------------------------------------------------


def test_正常な好み入力_200で推薦一覧が返る(executor: Executor) -> None:
    response = _post(_build_client(executor), "元気で前向きな子が好き")

    assert response.status_code == 200
    assert len(_body(response)["items"]) == DEFAULT_CHARACTER_COUNT


def test_正常系_推薦項目がちょうど5項目である(executor: Executor) -> None:
    """R-14: `response_model` が5項目以外をシリアライズ対象から除外する。"""
    response = _post(_build_client(executor), "元気で前向きな子が好き")

    assert all(set(item) == _EXPECTED_ITEM_KEYS for item in _body(response)["items"])


def test_正常系_順位が1から連番で並ぶ(executor: Executor) -> None:
    response = _post(_build_client(executor), "元気で前向きな子が好き")

    ranks = [item["rank"] for item in _body(response)["items"]]
    assert ranks == list(range(1, DEFAULT_CHARACTER_COUNT + 1))


def test_正常系_埋め込み器へ渡るのは正規化後の好み入力のみ(executor: Executor) -> None:
    embedder = FakeEmbedder()

    _post(_build_client(executor, embedder=embedder), "  元気な子  ")

    assert embedder.received_texts == ["元気な子"]


# --- タイムアウト（R-28・§7.3） ----------------------------------------------------------


def test_推論がタイムアウトを超える_504で返る(executor: Executor) -> None:
    client = _build_client(
        executor,
        embedder=FakeEmbedder(delay_seconds=_SLOW_DELAY_SECONDS),
        timeout_seconds=_SHORT_TIMEOUT_SECONDS,
    )

    response = _post(client, "元気で前向きな子が好き")

    assert response.status_code == 504
    assert _body(response)["code"] == ErrorCode.EMBEDDER_TIMEOUT.value


def test_タイムアウト_本文が同一のエラー形式である(executor: Executor) -> None:
    client = _build_client(
        executor,
        embedder=FakeEmbedder(delay_seconds=_SLOW_DELAY_SECONDS),
        timeout_seconds=_SHORT_TIMEOUT_SECONDS,
    )

    response = _post(client, "元気で前向きな子が好き")

    assert set(_body(response)) == {"code", "message"}


# --- DomainError の写像（§5.5） ----------------------------------------------------------


@pytest.mark.parametrize(
    ("preference", "expected_code"),
    [
        ("", ErrorCode.PREFERENCE_EMPTY),
        ("   ", ErrorCode.PREFERENCE_EMPTY),
        ("あ" * 201, ErrorCode.PREFERENCE_TOO_LONG),
    ],
)
def test_好み入力の拒否_422で返る(
    executor: Executor, preference: str, expected_code: ErrorCode
) -> None:
    response = _post(_build_client(executor), preference)

    assert response.status_code == 422
    assert _body(response)["code"] == expected_code.value


@pytest.mark.parametrize(
    "code",
    [
        ErrorCode.EMBEDDING_INDEX_EMPTY,
        ErrorCode.EMBEDDING_MODEL_ID_MISMATCH,
        ErrorCode.CHARACTER_COUNT_MISMATCH,
        ErrorCode.EMBEDDING_MODEL_UNAVAILABLE,
    ],
)
def test_候補データ不備_503で返る(executor: Executor, code: ErrorCode) -> None:
    client = _build_client(executor, provider=FakeCandidatesProvider(error=DomainError(code)))

    response = _post(client, "元気で前向きな子が好き")

    assert response.status_code == 503
    assert _body(response)["code"] == code.value


def test_拒否された好み入力では推論が1回も行われない(executor: Executor) -> None:
    """R-9: 長さ判定は推論の前。ルーターを通しても順序が保たれることの確認。"""
    embedder = FakeEmbedder()

    _post(_build_client(executor, embedder=embedder), "あ" * 201)

    assert embedder.call_count == 0


# --- 供給点（DI）の所在（O2） ------------------------------------------------------------


def test_モジュール読み込み時にエグゼキュータを生成しない() -> None:
    """O2: エグゼキュータの生成・破棄は composition root が持つ。

    import に副作用があると、テストごとの差し替えができず、プロセス内で
    プールが1つであることも保証できなくなる。
    """
    module_values = vars(recommendations_module).values()

    assert not [value for value in module_values if isinstance(value, Executor)]


@pytest.mark.parametrize(
    "supplier",
    [get_recommend_usecase, get_inference_executor, get_inference_timeout_seconds],
)
def test_供給点の既定は未結線を知らせる(supplier: Callable[[], object]) -> None:
    """既定は必ず失敗させる。結線漏れが 200 応答として静かに通らないようにする。"""
    with pytest.raises(NotImplementedError):
        supplier()
