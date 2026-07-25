# iMAS Chara Match

> 非公式のファン制作物です。

自然言語で書いた好みから、意味的に近いアイドルマスター765プロのキャラクターを推薦する Web ツール。

**MVP 相当が完成しています。** 推薦 API（feature 0001）と最小 Web UI（feature 0002）を
SDD フルサイクルで実装し、いずれも `main` にマージ済みです。

| 機能 | 内容 | 状態 |
|---|---|---|
| 0001 推薦 API | 好み入力 → コサイン類似度で14人を降順に返す（backend / Clean Architecture 4層） | ✅ 完了・マージ済み |
| 0002 推薦 UI | 自然文の入力欄と送信、近い順の一覧表示、エラー切り分け（frontend / React + Vite） | ✅ 完了・マージ済み |

## しくみ

ルールベースの相性診断とは異なり、テキストの意味の近さで推薦する。

1. キャラクターのプロフィール文（性格・印象的なエピソード）を、事前学習済みの日本語埋め込みモデルでベクトル化する
2. ユーザーが書いた好み入力も同じモデルでベクトル化する
3. 両者のコサイン類似度を計算し、値の大きい順にキャラクターを並べる

埋め込みモデルのファインチューニングは行わず、事前学習済みモデルをそのまま使う。

## 公開範囲

本リポジトリが公開するのは**コードのみ**（テキスト取得手順・ベクトル化・類似度計算）。
キャラクターのプロフィール原文と計算済みの埋め込みベクトルは含まない（`.gitignore` で追跡対象から除外）。

## 技術スタック

FastAPI (Python 3.13) + React 19 (Vite)。backend は Clean Architecture の4層構成。
詳細の単一の真実は [`.claude/profiles/python-fastapi/profile.yml`](.claude/profiles/python-fastapi/profile.yml)。

## セットアップ

前提: [uv](https://docs.astral.sh/uv/)（Python）と Node.js LTS。

```bash
# backend
cd backend
uv sync
uv run pre-commit install     # コミット時の品質ゲートを有効化
uv run uvicorn app.main:app --reload

# frontend
cd frontend
npm install
npm run dev
```

## 品質チェック

```bash
# backend
cd backend
uv run ruff check . && uv run ruff format --check . && uv run pyright
uv run lint-imports          # Clean Architecture の依存方向（import-linter）
uv run xenon --max-absolute B --max-modules B --max-average A app
uv run pytest

# frontend
cd frontend
npm run lint && npm run format:check && npm run typecheck
npm run arch:check           # 依存方向（dependency-cruiser）
npm run test -- --passWithNoTests && npm run build
```

## 開発の進め方

SDD（仕様駆動開発）で進める。AI が各段階を起草し、人間が各ゲートでレビューして承認する。

| 段階 | スキル | 出力 |
|---|---|---|
| 0. discover | `/discover` | `specs/<feature>/discovery.md`（Example Map） |
| 1. specify | `/specify` | `requirements.md`（EARS）＋ `acceptance.feature`（Gherkin） |
| 2. plan | `/plan` | `design.md`（DDD 設計・API 契約・データモデル） |
| 3. tasks | `/tasks` | `tasks.md`（作業分解） |
| 4. implement | `/implement` | テスト → 最小実装（TDD: red→green→refactor） |

前段が `Status: Approved` になるまで次段に進めない。この順序と、Clean Architecture の依存方向は
[`.claude/hooks/`](.claude/hooks/) のフックが編集時に決定論的に強制する。

- 規約の正本: [CLAUDE.md](CLAUDE.md)
- 用語集: [`.claude/skills/ubiquitous-language/`](.claude/skills/ubiquitous-language/SKILL.md)
- ハーネスの構成台帳: [HARNESS.md](HARNESS.md) / 運用ガイド: [USAGE.md](USAGE.md)

この開発ハーネスは汎用テンプレート [sdd-harness](https://github.com/NeoSolleil/sdd-harness) をベースにしている。

## License

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

MIT License — 詳細は [LICENSE](LICENSE) を参照。

## Author

Created and maintained by [NeoSoleil](https://github.com/NeoSolleil)
