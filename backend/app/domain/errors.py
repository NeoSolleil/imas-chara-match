"""ドメインのエラーコードと例外（design.md §5.4・§5.5）。

**非公開データを構造として締め出す**（R-15・R-27）:
`DomainError` のメッセージは `ErrorCode` ごとの固定テンプレートに、**識別子・件数・次元だけ**を
差し込んで組み立てる。プロフィール文・埋め込みベクトル・ファイルパス・元例外の文字列を
受け取る引数は**存在しない**。存在しないものは漏れない。

元例外の型・メッセージ・スタックが必要な場合は、送出側が**サーバ側ログにのみ**記録する。
"""

from enum import StrEnum
from typing import Final


class ErrorCode(StrEnum):
    """安定した内部エラーコード。API の `code` とログの語を同一にする（design.md §5.4）。

    design.md §5.5 の HTTP 写像表と1対1で対応する（14コード）。
    """

    PREFERENCE_EMPTY = "PREFERENCE_EMPTY"
    PREFERENCE_TOO_LONG = "PREFERENCE_TOO_LONG"
    EMBEDDING_MODEL_ID_MISMATCH = "EMBEDDING_MODEL_ID_MISMATCH"
    EMBEDDING_DIMENSION_MISMATCH = "EMBEDDING_DIMENSION_MISMATCH"
    EMBEDDING_ZERO_NORM = "EMBEDDING_ZERO_NORM"
    EMBEDDING_INDEX_EMPTY = "EMBEDDING_INDEX_EMPTY"
    EMBEDDING_INDEX_UNAVAILABLE = "EMBEDDING_INDEX_UNAVAILABLE"
    CHARACTER_CATALOG_UNAVAILABLE = "CHARACTER_CATALOG_UNAVAILABLE"
    CHARACTER_ID_SET_MISMATCH = "CHARACTER_ID_SET_MISMATCH"
    CHARACTER_COUNT_MISMATCH = "CHARACTER_COUNT_MISMATCH"
    CHARACTER_PROFILE_TEXT_EMPTY = "CHARACTER_PROFILE_TEXT_EMPTY"
    EMBEDDING_MODEL_UNAVAILABLE = "EMBEDDING_MODEL_UNAVAILABLE"
    EMBEDDER_TIMEOUT = "EMBEDDER_TIMEOUT"
    SIMILARITY_OUT_OF_RANGE = "SIMILARITY_OUT_OF_RANGE"


# 差し込み可能なプレースホルダは {identifiers}（識別子の列）・{expected_count}/{actual_count}
# （件数）・{expected_dimension}/{actual_dimension}（次元）のみ。
MESSAGE_TEMPLATES: Final[dict[ErrorCode, str]] = {
    ErrorCode.PREFERENCE_EMPTY: "preference must not be empty after normalization",
    ErrorCode.PREFERENCE_TOO_LONG: "preference must be at most 200 characters",
    ErrorCode.EMBEDDING_MODEL_ID_MISMATCH: "embedding model id mismatch: {identifiers}",
    ErrorCode.EMBEDDING_DIMENSION_MISMATCH: (
        "embedding dimension mismatch: expected {expected_dimension}, got {actual_dimension}"
    ),
    ErrorCode.EMBEDDING_ZERO_NORM: "embedding must have a finite, non-zero norm",
    ErrorCode.EMBEDDING_INDEX_EMPTY: "embedding index must contain at least one entry",
    ErrorCode.EMBEDDING_INDEX_UNAVAILABLE: "embedding index is unavailable",
    ErrorCode.CHARACTER_CATALOG_UNAVAILABLE: "character catalog is unavailable",
    ErrorCode.CHARACTER_ID_SET_MISMATCH: (
        "character id set mismatch between catalog and embedding index: {identifiers}"
    ),
    ErrorCode.CHARACTER_COUNT_MISMATCH: (
        "character count mismatch: expected {expected_count}, got {actual_count}"
    ),
    ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY: (
        "profile_text is empty for character(s): {identifiers}"
    ),
    ErrorCode.EMBEDDING_MODEL_UNAVAILABLE: "embedding model is unavailable",
    ErrorCode.EMBEDDER_TIMEOUT: "embedding inference timed out",
    ErrorCode.SIMILARITY_OUT_OF_RANGE: "similarity is out of the valid range -1..1",
}


class DomainError(Exception):
    """ドメイン固有の例外。安定した `ErrorCode` と、テンプレート由来の `message` を持つ。"""

    def __init__(
        self,
        code: ErrorCode,
        *,
        identifiers: tuple[str, ...] = (),
        expected_count: int | None = None,
        actual_count: int | None = None,
        expected_dimension: int | None = None,
        actual_dimension: int | None = None,
    ) -> None:
        self.code: ErrorCode = code
        self.message: str = MESSAGE_TEMPLATES[code].format(
            identifiers=", ".join(identifiers),
            expected_count=expected_count,
            actual_count=actual_count,
            expected_dimension=expected_dimension,
            actual_dimension=actual_dimension,
        )
        super().__init__(self.message)
