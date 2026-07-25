"""起動時に1回だけ候補集合を組み立て、その結果を保持する（design.md §7.2）。

`CandidatesProvider` ポート（application）の具象である。

**なぜ起動時に1回か**（R-18・R-19・R-26）:

- キャラクター側の埋め込みは事前計算済みで、リクエストごとに読み直す理由が無い。
  リクエスト経路に残る推論は好み入力の1本だけになる（R-18）。
- 同じファイル・同じ整列規則から毎回同じ集約が再構成されるので、
  プロセス再起動をまたいでも結果が変わらない（R-26）。

**なぜ失敗を「保持」するのか**（R-27 と同じ経路）:
組み立てに失敗しても**アプリは起動する**。受け入れシナリオが期待するのは
「起動に失敗する」ことではなく「推薦要求が失敗を返す」ことだからである。
保持した `DomainError` を `get()` のたびに送出することで、
不備の内容（`ErrorCode`）がそのまま HTTP の写像表に流れ、503 として返る。

失敗しても**再試行しない**。起動時の1回で確定させることが、
「同じ入力に対していつも同じ応答」（R-25）を単純に保つ。
"""

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Final

from app.domain.candidates import RecommendationCandidates
from app.domain.character import Character
from app.domain.embedding_index import EmbeddingIndex
from app.domain.errors import DomainError
from app.infrastructure.character_catalog_file import load_character_catalog
from app.infrastructure.config import Settings
from app.infrastructure.embedding_index_file import load_embedding_index

logger: Final = logging.getLogger(__name__)

CharacterCatalogLoader = Callable[[Path], tuple[Character, ...]]
EmbeddingIndexLoader = Callable[[Path], EmbeddingIndex]


class StartupCandidatesProvider:
    """組み立て済みの候補集合、または組み立て時の `DomainError` を保持する。"""

    def __init__(
        self,
        candidates: RecommendationCandidates | None,
        error: DomainError | None,
    ) -> None:
        if (candidates is None) == (error is None):
            raise ValueError("provider holds exactly one of candidates or error")
        self._candidates: RecommendationCandidates | None = candidates
        self._error: DomainError | None = error

    @classmethod
    def assemble(
        cls,
        settings: Settings,
        *,
        load_characters: CharacterCatalogLoader = load_character_catalog,
        load_embedding_index: EmbeddingIndexLoader = load_embedding_index,
    ) -> "StartupCandidatesProvider":
        """候補集合を組み立てる。**このメソッドは `DomainError` を送出しない。**

        （捕捉するのは `DomainError` だけである。domain が事後条件違反として投げる
        `ValueError` は、到達不能であることを前提にそのまま伝播させる。）

        起動を止めないことが目的である。失敗はインスタンスに保持され、`get()` で表面化する。
        """
        try:
            candidates = RecommendationCandidates.assemble(
                characters=load_characters(settings.character_catalog_path),
                embedding_index=load_embedding_index(settings.embedding_index_path),
                expected_model_id=settings.embedding_model_id,
                expected_dimension=settings.embedding_dimension,
                expected_character_count=settings.expected_character_count,
            )
        except DomainError as error:
            logger.warning(
                "recommendation candidates are unavailable",
                extra={"error_code": error.code.value},
            )
            # 保持する**その時点で** `__traceback__` を落とす。トレースバックが生きている限り、
            # ローダのフレームのローカル変数（台帳の全 `profile_text`・全ベクトル）が
            # 到達可能なまま残る（R-15・design.md §3.7）。`get()` 側のクリアは送出時にしか
            # 効かないため、`get()` を呼ばない `/health` だけが届くアイドル状態では窓が閉じない。
            return cls(None, error.with_traceback(None))

        logger.info(
            "recommendation candidates assembled",
            extra={
                "character_count": len(candidates.characters),
                "dimension": candidates.embedding_index.dimension,
            },
        )
        return cls(candidates, None)

    def get(self) -> RecommendationCandidates:
        """保持している候補集合を返す。組み立てに失敗していた場合は保持中の失敗を送出する。

        送出前に `__traceback__` を落とす。縮退運転（503）は例外的状態ではなく**定常状態**で、
        同じインスタンスを毎リクエスト再送出するため、Python が伝播のたびに継ぎ足すフレームが
        単調増加する。各フレームはそのリクエストのローカル変数を掴んだままなので、
        放置すれば「プロセスは生きているのにメモリが伸び続ける」状態になる。
        （`raise ... from None` は `__traceback__` を切らないため効かない。）
        """
        if self._error is not None:
            raise self._error.with_traceback(None)
        if self._candidates is None:
            # 到達不能: `__init__` がどちらか一方を保持することを不変条件にしている。
            raise ValueError("provider holds neither candidates nor error")
        return self._candidates
