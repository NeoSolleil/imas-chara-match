"""キャラクター台帳ローダのテスト（T18・design.md §6.1・§6.3・R-14／R-15／R-20）。

このローダは **`profile_text` が生存する唯一の場所**である。読み込み → 空判定（R-20）→ 破棄。
domain・application・adapters には到達しない。テストはその「到達しないこと」を、
戻り値の構造と失敗メッセージの走査の両面から確かめる。

失敗メッセージに**ファイルパスを含めない**（R-27 と同じ理由）。
"""

import json
import logging
from pathlib import Path

import pytest

from app.domain.character import CharacterKind
from app.domain.errors import DomainError, ErrorCode
from app.infrastructure.character_catalog_file import load_character_catalog
from tests.support.candidates import DEFAULT_CHARACTER_COUNT, build_catalog_payload
from tests.support.exception_chain import reachable_text

# フィクスチャのプロフィール文に必ず含まれる語。失敗メッセージ走査の目印にする。
_PROFILE_TEXT_MARKER = "印象的なエピソード"


def _write(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _catalog_file(tmp_path: Path, payload: object) -> Path:
    return _write(tmp_path / "characters.json", payload)


class TestValidCatalog:
    def test_14件のキャラクターを読み込む(self, tmp_path: Path) -> None:
        characters = load_character_catalog(_catalog_file(tmp_path, build_catalog_payload()))

        assert len(characters) == DEFAULT_CHARACTER_COUNT

    def test_識別子_表示名_種別を復元する(self, tmp_path: Path) -> None:
        characters = load_character_catalog(_catalog_file(tmp_path, build_catalog_payload()))

        first = characters[0]
        assert first.id.value == "char-a"
        assert first.display_name == "表示名-char-a"
        assert first.kind is CharacterKind.IDOL
        assert characters[-1].kind is CharacterKind.PRODUCER

    def test_プロフィール文はローダの外へ出ない(self, tmp_path: Path) -> None:
        """`profile_text` の寿命をこのモジュール内に閉じる（R-14・R-15・D2）。"""
        characters = load_character_catalog(_catalog_file(tmp_path, build_catalog_payload()))

        for character in characters:
            assert not hasattr(character, "profile_text")
            assert _PROFILE_TEXT_MARKER not in repr(character)


class TestUnreadableCatalog:
    """ファイル不在・パース失敗・キー欠落・型不正はすべて同じコードで表す（論点 O1 の決定）。"""

    def test_ファイルが存在しない(self, tmp_path: Path) -> None:
        with pytest.raises(DomainError) as raised:
            load_character_catalog(tmp_path / "missing.json")

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_json構文エラー(self, tmp_path: Path) -> None:
        broken = tmp_path / "characters.json"
        broken.write_text('{"characters": [', encoding="utf-8")

        with pytest.raises(DomainError) as raised:
            load_character_catalog(broken)

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_トップレベルが配列(self, tmp_path: Path) -> None:
        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, []))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_charactersキーの欠落(self, tmp_path: Path) -> None:
        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, {"schema_version": 1}))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    @pytest.mark.parametrize("missing_key", ["character_id", "display_name", "character_kind"])
    def test_レコードのキー欠落(self, tmp_path: Path, missing_key: str) -> None:
        payload = build_catalog_payload()
        records = payload["characters"]
        assert isinstance(records, list)
        del records[0][missing_key]

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_プロフィール文のキー欠落(self, tmp_path: Path) -> None:
        payload = build_catalog_payload()
        records = payload["characters"]
        assert isinstance(records, list)
        del records[0]["profile_text"]

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    @pytest.mark.parametrize("bad_value", [42, None, ["char-a"]])
    def test_識別子の型不正(self, tmp_path: Path, bad_value: object) -> None:
        payload = build_catalog_payload()
        records = payload["characters"]
        assert isinstance(records, list)
        records[0]["character_id"] = bad_value

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_レコードが辞書でない(self, tmp_path: Path) -> None:
        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, {"characters": ["char-a"]}))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_未知のキャラクター種別(self, tmp_path: Path) -> None:
        payload = build_catalog_payload()
        records = payload["characters"]
        assert isinstance(records, list)
        records[0]["character_kind"] = "mascot"

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_識別子が空文字(self, tmp_path: Path) -> None:
        payload = build_catalog_payload()
        records = payload["characters"]
        assert isinstance(records, list)
        records[0]["character_id"] = ""

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_CATALOG_UNAVAILABLE

    def test_失敗した例外からプロフィール文へ到達できない(self, tmp_path: Path) -> None:
        """R-15・design.md §3.7: 原文の寿命はこのモジュール内で切れる。

        `json.JSONDecodeError` は `.doc` にパース対象の**全文**を保持する。連鎖した元例外を
        1つでも残すと、その `DomainError` を起動時に保持するプロバイダ経由で、
        台帳の原文がプロセス寿命ぶん到達可能になる。
        """
        marker = "この目印はプロフィール文にしか現れない"
        broken = tmp_path / "characters.json"
        broken.write_text(f'{{"characters": [{{"profile_text": "{marker}"}}', encoding="utf-8")

        with pytest.raises(DomainError) as raised:
            load_character_catalog(broken)

        # 検出器の性質に依存しない直接の主張。連鎖そのものが存在しない。
        assert raised.value.__cause__ is None
        assert raised.value.__context__ is None
        assert marker not in reachable_text(raised.value)

    def test_元例外の型をログに残す(self, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
        """連鎖を断っても切り分けの手掛かりは失われない（`cause_type` はログに残る）。"""
        broken = tmp_path / "characters.json"
        broken.write_text('{"characters": [', encoding="utf-8")

        with caplog.at_level(logging.DEBUG), pytest.raises(DomainError):
            load_character_catalog(broken)

        cause_types = [getattr(record, "cause_type", None) for record in caplog.records]
        assert "JSONDecodeError" in cause_types

    def test_失敗メッセージにファイルパスが現れない(self, tmp_path: Path) -> None:
        missing = tmp_path / "very-distinctive-catalog-name.json"

        with pytest.raises(DomainError) as raised:
            load_character_catalog(missing)

        message = raised.value.message
        assert "very-distinctive-catalog-name" not in message
        assert str(tmp_path) not in message


class TestEmptyProfileText:
    """R-20: 空のプロフィール文は、識別子を特定できる形で失敗させる。"""

    def test_1件が空(self, tmp_path: Path) -> None:
        payload = build_catalog_payload(empty_profile_text_for=("char-b",))

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY
        assert raised.value.message == "profile_text is empty for character(s): char-b"

    def test_複数件が空_識別子が昇順で列挙される(self, tmp_path: Path) -> None:
        payload = build_catalog_payload(empty_profile_text_for=("char-d", "char-b"))

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY
        assert raised.value.message == "profile_text is empty for character(s): char-b, char-d"

    def test_空白のみのプロフィール文も空とみなす(self, tmp_path: Path) -> None:
        payload = build_catalog_payload()
        records = payload["characters"]
        assert isinstance(records, list)
        records[1]["profile_text"] = "   \n\t"

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert raised.value.code is ErrorCode.CHARACTER_PROFILE_TEXT_EMPTY
        assert "char-b" in raised.value.message

    def test_失敗メッセージにプロフィール文の断片が現れない(self, tmp_path: Path) -> None:
        """R-15: 識別子は載せてよいが、原文は一切載せない。"""
        payload = build_catalog_payload(empty_profile_text_for=("char-b",))

        with pytest.raises(DomainError) as raised:
            load_character_catalog(_catalog_file(tmp_path, payload))

        assert _PROFILE_TEXT_MARKER not in str(raised.value)
        assert _PROFILE_TEXT_MARKER not in raised.value.message
