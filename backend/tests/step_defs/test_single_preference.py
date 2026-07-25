"""束ね: 好み入力1件に対する推薦（Rule R-1・T22）。

**ウォーキングスケルトン**である。HTTP → adapters → application → domain →
infrastructure（候補ファイル・偽の埋め込みモデル）→ composition root の lifespan まで、
縦の経路が1本つながっていることをこの1シナリオで確かめる。

Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature` を**相対参照**する
（`tests.conftest.FEATURE_FILE`）。backend/ 配下へコピーしない。
束ねるのは `@R-1` の1シナリオのみで、残り37シナリオは Phase 6（T23〜T31）が担当する。
"""

from pytest_bdd import scenario

from tests.conftest import FEATURE_FILE


@scenario(FEATURE_FILE, "自然文の好み入力に推薦一覧が返る")
def test_自然文の好み入力に推薦一覧が返る() -> None:
    """@R-1: 好み入力1件に対して推薦一覧が返る。"""
