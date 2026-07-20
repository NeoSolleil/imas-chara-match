"""推薦エンドポイント（design.md §5.1・§7.3）。

**薄いコントローラである。** ここにビジネスロジックは無い。役割は3つだけ:

1. 本文を `RecommendRequest` として受け取り、ユースケースへ渡す。
2. 同期の推論を**イベントループの外**（専用エグゼキュータ）へ退避し、タイムアウトを掛ける。
3. domain の `Recommendation` を応答 DTO へ変換して返す。

**`infrastructure` を import しない**（design.md §4.2）。依存するのは application の抽象と
`schemas` だけである。具象の供給点（`get_*`）は本モジュールに置き、実際の結線は
composition root（`app/main.py`）が `dependency_overrides` で行う。

**エグゼキュータとタイムアウト値を自前で作らない**（論点 O2 の決定）。
生成・破棄の所有者は composition root（lifespan）であり、ここは供給点経由で受け取るだけである。
モジュールレベルで `ThreadPoolExecutor` を作ると、import に副作用が生まれ、
「プロセス全体でプールが1つ」（NFR-2 の直列化の前提）もテストでの差し替えも壊れる。
"""

import asyncio
from concurrent.futures import Executor
from functools import partial
from typing import Annotated, Final

from fastapi import APIRouter, Depends

from app.adapters.schemas.recommendation import (
    RecommendationResponse,
    RecommendRequest,
    to_recommendation_response,
)
from app.application.recommend_characters import (
    RecommendCharactersInput,
    RecommendCharactersUseCase,
)
from app.domain.errors import DomainError, ErrorCode
from app.domain.recommendation import Recommendation

# 好み入力は個人の嗜好を含むユーザー生成テキストなので、URL に載せない（§5.1）。
# `GET` ＋クエリ文字列にせず、リクエストボディで受け取る。
RECOMMENDATIONS_PATH: Final = "/api/recommendations"

_NOT_WIRED = (
    "recommendation dependencies are not wired; the composition root must override this supplier"
)

router = APIRouter(tags=["recommendations"])


def get_recommend_usecase() -> RecommendCharactersUseCase:
    """ユースケースの供給点。既定は未結線（`main.py` が override する）。"""
    raise NotImplementedError(_NOT_WIRED)


def get_inference_executor() -> Executor:
    """推論用エグゼキュータの供給点。**ここでは生成しない**（O2）。"""
    raise NotImplementedError(_NOT_WIRED)


def get_inference_timeout_seconds() -> float:
    """推論のタイムアウト秒の供給点（既定値は設定が持つ。テストは短い値を注入する）。"""
    raise NotImplementedError(_NOT_WIRED)


async def _execute_with_timeout(
    usecase: RecommendCharactersUseCase,
    raw_preference: str,
    executor: Executor,
    timeout_seconds: float,
) -> Recommendation:
    """同期のユースケースを別スレッドで実行し、タイムアウトを掛ける（R-28・NFR-2）。

    **既知の限界（design.md K6・G4 で受容済み）**: `asyncio.wait_for` は待機を打ち切るだけで、
    走っているスレッドは止められない。クライアントには 504 を返すが、裏の推論は完走してから
    結果が捨てられる。
    """
    loop = asyncio.get_running_loop()
    call = partial(usecase.execute, RecommendCharactersInput(raw_preference))
    try:
        return await asyncio.wait_for(loop.run_in_executor(executor, call), timeout=timeout_seconds)
    except TimeoutError as timed_out:
        # 待ち時間の超過を、他の失敗と同じ語彙（`ErrorCode`）へ翻訳する。
        raise DomainError(ErrorCode.EMBEDDER_TIMEOUT) from timed_out


@router.post(RECOMMENDATIONS_PATH, response_model=RecommendationResponse)
async def recommend_characters(
    request: RecommendRequest,
    usecase: Annotated[RecommendCharactersUseCase, Depends(get_recommend_usecase)],
    executor: Annotated[Executor, Depends(get_inference_executor)],
    timeout_seconds: Annotated[float, Depends(get_inference_timeout_seconds)],
) -> RecommendationResponse:
    """好み入力1件に対する推薦一覧を返す。

    `DomainError` は捕捉しない。`error_handling` の専用ハンドラが §5.5 の写像表どおりの
    ステータスと形へ変換する（エラー本文の生成箇所を1つに保つ）。
    """
    recommendation = await _execute_with_timeout(
        usecase, request.preference, executor, timeout_seconds
    )
    return to_recommendation_response(recommendation)
