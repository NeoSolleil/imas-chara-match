"""キャラクター台帳（`characters.json`）のローダ（design.md §6.1・§6.3）。

**このモジュールは `profile_text` が生存する唯一の場所である。**
読み込み → 空判定（R-20）→ 破棄。domain の `Character` に `profile_text` フィールドが
存在しないため、検証を終えた原文はどこにも保持されず、application・adapters へ到達しない
（R-14・R-15 の「原文の寿命を切る」・design.md §3.7）。

**infrastructure は「読んで形にする」だけ**（design.md §6.3）。
台帳と埋め込みインデックスにまたがる整合性（R-16〜R-24）の判定は domain の
`RecommendationCandidates.assemble` が行う。ここが担うのは、
ファイルとして読めるか（`CHARACTER_CATALOG_UNAVAILABLE`・論点 O1 の決定）と、
プロフィール文が空でないか（`CHARACTER_PROFILE_TEXT_EMPTY`・R-20）の2点だけである。

**失敗メッセージにファイルパスを含めない**（R-27 と同じ理由）。
調査に必要な情報はサーバ側ログにのみ記録する。
"""

import json
import logging
from pathlib import Path
from typing import Final

from app.domain.character import Character, CharacterId, CharacterKind
from app.domain.errors import DomainError, ErrorCode
from app.infrastructure._json_reading import (
    MALFORMED,
    as_list,
    as_mapping,
    require_str,
    unavailable,
)

logger: Final = logging.getLogger(__name__)

_CHARACTERS_KEY: Final = "characters"

# 読み取りの部品と「壊れ方」の一覧は `_json_reading` が持つ。
# このモジュールが決めるのは、それらを `CHARACTER_CATALOG_UNAVAILABLE` へ写像することだけである。
_UNAVAILABLE_EVENT: Final = "character catalog is unavailable"


def load_character_catalog(path: Path) -> tuple[Character, ...]:
    """台帳ファイルを読み、`Character` の列を返す。

    Raises:
        DomainError: 読めない・壊れている場合（`CHARACTER_CATALOG_UNAVAILABLE`）、
            またはプロフィール文が空のキャラクターがある場合
            （`CHARACTER_PROFILE_TEXT_EMPTY`・識別子付き）。
    """
    records = _read_records(path)
    characters: list[Character] = []
    blank_profile_ids: list[str] = []

    for record in records:
        character, profile_text = _parse_record(record)
        characters.append(character)
        if not profile_text.strip():
            blank_profile_ids.append(character.id.value)
        # `profile_text` はここで参照を失う。次の反復で束縛が上書きされ、
        # 呼び出し元へ返る値（`characters`）には一切含まれない。

    _verify_profile_texts_present(blank_profile_ids)
    return tuple(characters)


def _read_records(path: Path) -> list[object]:
    try:
        payload: object = json.loads(path.read_text(encoding="utf-8"))
        return as_list(as_mapping(payload)[_CHARACTERS_KEY])
    except MALFORMED as cause:
        error = _unavailable(cause)
    raise error  # `except` の外で送出し、元例外への連鎖を断つ（`_unavailable` の注記）。


def _parse_record(raw_record: object) -> tuple[Character, str]:
    """1レコードを `Character` と（この場限りの）プロフィール文へ分解する。"""
    try:
        record = as_mapping(raw_record)
        character = Character(
            id=CharacterId(require_str(record, "character_id")),
            display_name=require_str(record, "display_name"),
            kind=CharacterKind(require_str(record, "character_kind")),
        )
        return character, require_str(record, "profile_text")
    except MALFORMED as cause:
        error = _unavailable(cause)
    raise error  # `except` の外で送出し、元例外への連鎖を断つ（`_unavailable` の注記）。


def _verify_profile_texts_present(blank_profile_ids: list[str]) -> None:
    """R-20: 空のプロフィール文を、識別子を特定できる形で失敗させる（原文は載せない）。"""
    if blank_profile_ids:
        raise DomainError(
            ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY,
            identifiers=tuple(sorted(blank_profile_ids)),
        )


def _unavailable(cause: Exception) -> DomainError:
    """読み取りの失敗を `CHARACTER_CATALOG_UNAVAILABLE` として表明する。

    元例外のメッセージを記録しないのは、パース失敗の文言に台帳の中身が混ざりうるためである
    （R-15）。切り分けに要る情報は「どのファイルのどの種類の壊れ方か」までで足りる。
    """
    return unavailable(logger, ErrorCode.CHARACTER_CATALOG_UNAVAILABLE, _UNAVAILABLE_EVENT, cause)
