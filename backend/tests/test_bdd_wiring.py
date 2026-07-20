"""T01 のテスト土台そのものを守る回帰テスト。

Gherkin 原本は specs/ 側の1ファイルだけであり、backend/ 配下へコピーしない
（コピーすると原本と実行対象が二重管理になり、仕様と実装が静かに乖離する）。
"""

from pathlib import Path

from tests.conftest import FEATURE_FILE, REPO_ROOT


def test_gherkin原本_相対参照で解決できる() -> None:
    feature = Path(FEATURE_FILE)

    assert feature.is_file()
    assert feature.relative_to(REPO_ROOT) == Path(
        "specs/0001-preference-recommendation/acceptance.feature"
    )


def test_gherkin原本_backend配下にコピーが存在しない() -> None:
    backend_root = REPO_ROOT / "backend"

    copies = [p for p in backend_root.rglob("*.feature") if ".venv" not in p.parts]

    assert copies == []
