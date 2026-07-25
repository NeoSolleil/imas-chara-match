"""T05: `CharacterId` / `CharacterKind` / `Character`（design.md §3.2・D2）。

`Character` に `profile_text` フィールドが**存在しない**ことを構造として固定する（R-14・R-15）。
存在しないものは推薦レスポンスにもログにも漏れない。
"""

import dataclasses

import pytest

from app.domain.character import Character, CharacterId, CharacterKind


def test_characterid_値を保持する() -> None:
    assert CharacterId("char-a").value == "char-a"


def test_characterid_空文字は拒否される() -> None:
    with pytest.raises(ValueError):
        CharacterId("")


def test_characterid_同じ値どうしは等価である() -> None:
    assert CharacterId("char-a") == CharacterId("char-a")


def test_characterid_昇順比較がタイブレーク鍵として機能する() -> None:
    """R-3: 類似度が同値のときの整列第2キー。"""
    ids = [CharacterId("char-c"), CharacterId("char-a"), CharacterId("char-b")]

    assert sorted(ids) == [CharacterId("char-a"), CharacterId("char-b"), CharacterId("char-c")]
    assert CharacterId("char-a") < CharacterId("char-b")


def test_characterkind_アイドルとプロデューサーの2値のみを持つ() -> None:
    assert {kind.value for kind in CharacterKind} == {"idol", "producer"}
    assert CharacterKind.IDOL.value == "idol"
    assert CharacterKind.PRODUCER.value == "producer"


def test_character_識別子と表示名と種別を保持する() -> None:
    character = Character(id=CharacterId("char-a"), display_name="キャラA", kind=CharacterKind.IDOL)

    assert character.id == CharacterId("char-a")
    assert character.display_name == "キャラA"
    assert character.kind is CharacterKind.IDOL


def test_character_表示名が空だと拒否される() -> None:
    with pytest.raises(ValueError):
        Character(id=CharacterId("char-a"), display_name="", kind=CharacterKind.IDOL)


def test_character_プロフィール文と埋め込みのフィールドを持たない() -> None:
    """D2: 非公開データを型の構造で締め出す（R-14）。"""
    field_names = {field.name for field in dataclasses.fields(Character)}

    assert field_names == {"id", "display_name", "kind"}
    assert "profile_text" not in field_names
    assert "embedding" not in field_names


def test_character_不変でありハッシュ可能である() -> None:
    """`frozen=True` の帰結。`CharacterId` は集合・辞書の鍵として使う（design.md §3.2・§3.4）。"""
    character = Character(id=CharacterId("char-a"), display_name="キャラA", kind=CharacterKind.IDOL)

    assert {CharacterId("char-a"), CharacterId("char-a")} == {CharacterId("char-a")}
    assert hash(character) == hash(
        Character(id=CharacterId("char-a"), display_name="キャラA", kind=CharacterKind.IDOL)
    )
