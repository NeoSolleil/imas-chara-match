"""Composition root: FastAPI application wiring（design.md §7.2・§4.2）。

**全レイヤに依存してよい唯一の場所**であり、import-linter のレイヤ契約の外にある。
ここでしか行わないことは3つ:

1. **起動時に1回だけ**の重い初期化（`RuriEmbedder.load()` と候補集合の組み立て）。
2. **推論用エグゼキュータの生成と破棄**（論点 O2 の決定 (a)。所有者は adapters ではない）。
3. `adapters/api` に置かれた供給点（`get_*`）の `dependency_overrides` による結線。

**どちらの初期化が失敗してもアプリは起動する**（§7.2）。受け入れシナリオ（R-27・R-20〜R-24）が
期待するのは「起動に失敗する」ことではなく「推薦要求が失敗を返す」ことである。
失敗は `RuriEmbedder` と `StartupCandidatesProvider` がそれぞれ保持し、リクエストのたびに
同じ `DomainError` として表面化して、写像表どおりの 503 になる。

**ここでエラーメッセージを組み立てない**（R-15・R-27）。ロード失敗の元例外の型・
メッセージ・スタックは `RuriEmbedder.load()` がサーバ側ログにだけ記録済みであり、
外へ出る文字列は `adapters/api/error_handling` の1箇所だけが作る。
"""

from collections.abc import AsyncGenerator, Callable
from concurrent.futures import Executor, ThreadPoolExecutor
from contextlib import AbstractAsyncContextManager, asynccontextmanager, suppress
from dataclasses import dataclass
from typing import Final, cast

from fastapi import FastAPI

from app.adapters.api.error_handling import register_error_handlers
from app.adapters.api.recommendations import (
    get_inference_executor,
    get_inference_timeout_seconds,
    get_recommend_usecase,
    router,
)
from app.application.recommend_characters import RecommendCharactersUseCase
from app.domain.errors import DomainError
from app.infrastructure.config import Settings
from app.infrastructure.ruri_embedder import RuriEmbedder
from app.infrastructure.startup_candidates_provider import StartupCandidatesProvider

APP_TITLE: Final = "iMAS Chara Match API"

# 推論スレッドの名前。ログでイベントループのスレッドと区別できるようにする。
_INFERENCE_THREAD_PREFIX: Final = "inference"


@dataclass(frozen=True, slots=True)
class RecommendationRuntime:
    """lifespan が1回だけ組み立て、シャットダウンで破棄する実行時資源。"""

    usecase: RecommendCharactersUseCase
    executor: Executor


def health() -> dict[str, str]:
    """Liveness probe."""
    return {"status": "ok"}


def build_runtime(settings: Settings) -> RecommendationRuntime:
    """起動時の初期化を1回だけ行う（§7.2）。**`DomainError` を送出しない。**"""
    embedder = RuriEmbedder(settings.embedding_model_id)
    # ロード失敗はここで握るが、握りつぶすのではない。`RuriEmbedder` が未ロード状態を保持し、
    # `embed_preference` が毎回 `EMBEDDING_MODEL_UNAVAILABLE` を送出する（R-27）。
    with suppress(DomainError):
        embedder.load()

    # 台帳と埋め込みインデックスの読み込み・整合性検証も起動時の1回だけ（R-18・R-26）。
    # `assemble` は例外を送出せず、失敗を保持して `get()` で表面化させる。
    provider = StartupCandidatesProvider.assemble(settings)

    return RecommendationRuntime(
        usecase=RecommendCharactersUseCase(embedder=embedder, candidates_provider=provider),
        executor=ThreadPoolExecutor(
            max_workers=settings.inference_max_workers,
            thread_name_prefix=_INFERENCE_THREAD_PREFIX,
        ),
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    """アプリを組み立てる。テストは短いタイムアウト等の設定を注入する。"""
    resolved = Settings() if settings is None else settings
    app = FastAPI(title=APP_TITLE, lifespan=_lifespan_for(resolved))
    register_error_handlers(app)
    app.include_router(router)
    app.add_api_route("/health", health, methods=["GET"])
    _wire_dependencies(app, resolved)
    return app


def _lifespan_for(settings: Settings) -> Callable[[FastAPI], AbstractAsyncContextManager[None]]:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        runtime = build_runtime(settings)
        app.state.recommendation_runtime = runtime
        try:
            yield
        finally:
            # **キュー待ちの推論を破棄して畳む。** これを捨てないと、タイムアウト済みの
            # 推論（K6 の縮退）の後ろに溜まった要求まで順に走り切ってから停止することになる
            # （`max_workers` は1なので直列である）。
            # 実行中のスレッドは止められない。`ThreadPoolExecutor` は
            # `threading._register_atexit` でワーカーを join するため、`wait=False` でも
            # プロセス終了時にその1本の完了は待つ。ここで縮められるのは待ち行列の分だけである。
            runtime.executor.shutdown(wait=False, cancel_futures=True)

    return lifespan


def _wire_dependencies(app: FastAPI, settings: Settings) -> None:
    """`adapters/api` の供給点に具象を結線する（§4.2）。

    ユースケースとエグゼキュータは lifespan が作るため、`app.state` を**その都度読む**
    ラムダで結線する（結線時点ではまだ存在しない）。
    """
    app.dependency_overrides[get_recommend_usecase] = lambda: _runtime(app).usecase
    app.dependency_overrides[get_inference_executor] = lambda: _runtime(app).executor
    app.dependency_overrides[get_inference_timeout_seconds] = lambda: (
        settings.inference_timeout_seconds
    )


def _runtime(app: FastAPI) -> RecommendationRuntime:
    return cast(RecommendationRuntime, app.state.recommendation_runtime)


app = create_app()
