"""pytest / pytest-bdd の共通土台（T01）。

受け入れシナリオの Gherkin 原本は `specs/0001-preference-recommendation/acceptance.feature`
ただ1つであり、**backend/ 配下へコピーしない**。ここではリポジトリルートを基準に原本を
解決した絶対パスを公開し、各ステップ定義モジュールが
`@scenario(FEATURE_FILE, "シナリオ名")` の明示バインドで参照する。
"""

from pathlib import Path

# backend/tests/conftest.py → parents[0]=tests, [1]=backend, [2]=リポジトリルート
REPO_ROOT: Path = Path(__file__).resolve().parents[2]

FEATURE_DIR: Path = REPO_ROOT / "specs" / "0001-preference-recommendation"

# pytest-bdd の `@scenario()` へ渡す原本のパス（絶対パス・文字列）。
FEATURE_FILE: str = str(FEATURE_DIR / "acceptance.feature")
