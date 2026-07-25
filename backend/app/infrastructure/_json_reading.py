"""2つのファイルローダが共有する JSON 読み取りヘルパ（design.md §6.3）。

台帳（`character_catalog_file`）と埋め込みインデックス（`embedding_index_file`）は、
**同じ「読んで形にする」責務**を別の `ErrorCode` で表明する。読み取りの部品を逐語で
複製すると、片方だけに検査を足したときに静かに drift する（実際に `NaN` の検査で起きた）。
そこで部品はここに1つだけ置き、**`ErrorCode` の出し分けだけを呼び出し側の責務**として残す。

**失敗メッセージにファイルパスも元例外の文字列も含めない**（R-15・R-27）。
`unavailable` が記録するのは元例外の**型だけ**である（パース失敗の文言には
プロフィール文や埋め込みベクトルの断片が混ざりうる）。
"""

import json
import logging
import math
from typing import Final, cast

from app.domain.errors import DomainError, ErrorCode

# 読み取り時に想定される「壊れ方」。呼び出し側がそれぞれの `ErrorCode` へ写像する。
# `DomainError` はここに含まれないため、domain の不変条件による失敗はそのまま伝播する。
MALFORMED: Final = (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError)


def as_mapping(value: object) -> dict[str, object]:
    """JSON の値を「キーが文字列の辞書」として扱う（JSON のキーは常に文字列である）。"""
    if not isinstance(value, dict):
        raise TypeError("expected a JSON object")
    return cast("dict[str, object]", value)


def as_list(value: object) -> list[object]:
    if not isinstance(value, list):
        raise TypeError("expected a JSON array")
    return cast("list[object]", value)


def require_str(record: dict[str, object], key: str) -> str:
    value = record[key]
    if not isinstance(value, str):
        raise TypeError(f"{key} must be a string")
    return value


def require_int(record: dict[str, object], key: str) -> int:
    value = record[key]
    # `bool` は `int` の派生なので、明示的に除外する。
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{key} must be an integer")
    return value


def require_finite_float(value: object) -> float:
    """JSON の数値をそのまま `float` にする。**丸め・再計算をしない**（R-26）。

    `json.loads` は裸の `NaN` / `Infinity` / `-Infinity` を既定で受理する。非有限値は
    `Embedding` のノルム0ガード（`nan <= 0.0` は偽）を素通りし、推薦要求のたびに
    `SIMILARITY_OUT_OF_RANGE`（500）として表面化してしまう。候補データの不備は
    **起動時に確定して 503 になる**（design.md §6.3・§7.2・G2）ので、型不正としてここで弾く。
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError("vector elements must be numbers")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("vector elements must be finite numbers")
    return number


def unavailable(
    logger: logging.Logger, code: ErrorCode, event: str, cause: Exception
) -> DomainError:
    """元例外の**型だけ**をサーバ側ログへ残し、レスポンスには載らない失敗を返す。

    **呼び出し側は、返った `DomainError` を `except` ブロックの外で送出すること。**
    `json.JSONDecodeError` は `.doc` にパース対象の**全文**（プロフィール文・ベクトル列）を
    保持する。この `DomainError` は起動時のプロバイダに保持されるため、元例外への連鎖を
    1つでも残すと原文がプロセス寿命ぶん到達可能になる（R-15・design.md §3.7）。
    `raise ... from None` では足りない — `__cause__` は消えるが `__context__` は残る。
    """
    logger.warning(event, extra={"error_code": code.value, "cause_type": type(cause).__name__})
    return DomainError(code)
