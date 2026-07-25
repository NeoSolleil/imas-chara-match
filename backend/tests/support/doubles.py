"""application のポートに対するテストダブル（T12・C2）。

実モデル・実データを使わずに、シナリオが要求する観測を可能にする。

- **推論回数の計数**（R-9・R-18）: `FakeEmbedder.call_count`。
- **渡された文字列の記録**（R-11）: `FakeEmbedder.received_texts` に
  正規化後の `Preference.value` だけが現れることを検証できる。
- **遅延の注入**（R-28）: タイムアウトの検証に使う。実時間は短く保つ（KT6）。
- **例外の注入**（R-27）: モデル障害を表現する。
- **保持中の `DomainError`**（R-16〜R-24）: `FakeCandidatesProvider(error=...)`。
"""

import time

from app.domain.candidates import RecommendationCandidates
from app.domain.embedding import Embedding
from app.domain.errors import DomainError
from tests.support.candidates import build_candidates
from tests.support.vectors import query_embedding


class FakeEmbedder:
    """`Embedder` ポートのテストダブル。常に同じ埋め込みを返す。"""

    def __init__(
        self,
        embedding: Embedding | None = None,
        *,
        delay_seconds: float = 0.0,
        error: Exception | None = None,
    ) -> None:
        self._embedding: Embedding = query_embedding() if embedding is None else embedding
        self._delay_seconds: float = delay_seconds
        self._error: Exception | None = error
        self.call_count: int = 0
        self.received_texts: list[str] = []

    def embed_preference(self, text: str) -> Embedding:
        # 例外・遅延より先に数える。「推論を試みたか」が R-9 の観測点だからである。
        self.call_count += 1
        self.received_texts.append(text)
        if self._delay_seconds > 0.0:
            time.sleep(self._delay_seconds)
        if self._error is not None:
            raise self._error
        return self._embedding


class FakeCandidatesProvider:
    """`CandidatesProvider` ポートのテストダブル。

    起動時の組み立てに成功した状態（集約を返す）と、失敗した状態
    （保持中の `DomainError` を毎回送出する）の両方を表現する。
    """

    def __init__(
        self,
        candidates: RecommendationCandidates | None = None,
        *,
        error: DomainError | None = None,
    ) -> None:
        self._error: DomainError | None = error
        # 何も指定されなければ「正常に組み立てられた既定の14件」を供給する。
        self._candidates: RecommendationCandidates | None = (
            build_candidates() if candidates is None and error is None else candidates
        )
        self.call_count: int = 0

    def get(self) -> RecommendationCandidates:
        self.call_count += 1
        if self._error is not None:
            raise self._error
        if self._candidates is None:
            raise ValueError("FakeCandidatesProvider requires candidates or error")
        return self._candidates
