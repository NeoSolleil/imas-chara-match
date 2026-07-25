# 推薦 UI（Recommendation UI・最小 Web UI）（Design）

Status: Approved

入力: `specs/0002-recommendation-ui/requirements.md`（Status: Approved・R-1〜R-25）
受け入れ基準: `specs/0002-recommendation-ui/acceptance.feature`（27シナリオ・全て `@e2e`）
背景: `specs/0002-recommendation-ui/discovery.md`（Status: Approved）
接続先 backend 契約: `specs/0001-preference-recommendation/design.md` §5（API 契約・**変更不可**）
スタック: `.claude/profiles/python-fastapi/profile.yml`（frontend = React 19 + Vite 6 + TS strict / vitest）

---

## 1. 概要・対象 EARS 要件

feature 0001 の推薦 API（`POST /api/recommendations`）を「人が初めて触れる形」に落とす**薄い純 UI**を設計する。
ユーザーが自然文の好み入力（`preference`）を書いて送信ボタンを押すと、backend が返した推薦（`recommendation`）を
`rank` 昇順で表示する。**業務ルール（長さ・正規化・整列・`similarity` 値域）は再実装しない**。UI は backend 契約に
忠実に従い、(a) `similarity` の数値を一切出さず順位のみで見せる、(b) エラーを HTTP クラス単位で日本語に切り分ける、
(c) 送信中／一覧／エラー／初期の4状態をクリーンに遷移する、の3点に責務を絞る。

- **対象要件**: 機能要件 **R-1〜R-25**（全25件）。§11 のトレーサビリティ表で全件を設計要素へ写像する。
- **DoD**: vitest（Dumb コンポーネント・`lib/` 純関数・状態機械リデューサ・取得フックの分岐）が green
  ＋ 実 backend に手動接続して目視確認まで。**`@e2e`（playwright-bdd）の配線は別タスク**。ただし `data-testid` は
  最初から本設計どおり付与し、後続の E2E がテキストや DOM 構造に依存せず状態を観測できるようにする。

### 用語（`ubiquitous-language` への追加提案・requirements.md §用語と一致）

requirements.md が提案した UI 固有語7語（`recommendation_view` / `preference_input` / `submit_button` /
`recommendation_list` / `loading_indicator` / `error_message` / `initial_state`）を設計語彙・識別子として採用する。
既存語（`preference`・`recommendation`・`recommendation_item`・`rank`・`similarity`・`character`・`character_kind`）は
定義どおり。**`similarity` は本 UI では数値を画面に出さない**（R-6）。用語集への行追加は plan 承認時に確定する。

---

## 2. フロント設計の中心的判断（要約表）

| # | 判断 | 理由 | 節 |
| --- | --- | --- | --- |
| **D1** | **SWR を導入しない**。取得は自作の薄いフック `useRecommendation` ＋ **純粋リデューサ**で行う | §2.1 | 5・6 |
| **D2** | **stale 応答破棄（R-22）は「リクエスト世代カウンタ」**で行い、判定を**純粋リデューサ**に閉じる | 生成カウンタ＋世代一致判定は副作用のない関数にでき、vitest で決定的に検証できる（AbortController は補助） | §2.2・6 |
| **D3** | **二重送信防止（R-20）は送信ボタンの `disabled`（＋Smart 側の in-flight ガード）**で行う | R-20 は UI の関門、R-22 は下層の正しさの網。責務と検証層を分ける（§2.3 の両立整理） | §4・7 |
| **D4** | **エラー分類（HTTP status → エラー種別 → 日本語文言）は `lib/` の純関数** `describeFailure` に置く | FW 非依存・分岐網羅が vitest で容易（`lib-stays-pure`） | §4・6 |
| **D5** | **api を import できるのは Smart（`components/pages`）のみ**。`fetch` は `src/api/client.ts` の1箇所 | depcruise `only-pages-import-api` / `api-is-not-ui` / profile `forbidden_patterns.outside_api_dir` | §3・5 |
| **D6** | **レスポンス形の検証（R-17）は api 層で `unknown`＋絞り込み**。`any` を書かない | TS strict・profile `forbidden_patterns.anywhere: ": any"` | §5 |
| **D7** | **Vite `server.proxy` で `/api` → `http://localhost:8000`**、`VITE_API_BASE_URL` は空（相対パス） | backend 無改修・本番の同一オリジン配信と整合 | §8 |
| **D8** | **見た目は Tailwind のデザイントークン**で表現（R-10 の種別区別・R-11 の折返し）。導入は要ゲート | `design` スキルの方針。マジック値を散らさない | §10・12 |

### 2.1 SWR を導入するか — **導入しない（D1）**

`frontend-architecture` は SWR 前提だが、本 feature の取得は **submit で発火する非冪等 POST** であり、
SWR が本来提供する価値（**キャッシュ・重複排除・バックグラウンド再検証・コンポーネント間のキャッシュ共有**）が
**どれも当てはまらない**。毎回の送信は一意のペイロードで、キャッシュも再検証も不要。一方で本 feature が
必ず満たすべき難所（stale 破棄 R-22・単一 in-flight R-20・状態遷移のクリーンさ R-23〜R-25）は、SWR を入れても
**結局こちらで明示実装する**必要がある。`useSWRMutation` は `data`/`isMutating`/`error` を与えるが、
**「最後に発行したリクエストの結果のみ反映」（R-22）は SWR の解決順序に委ねると保証が曖昧**になる。

→ **依存を増やさず**、状態遷移を**純粋リデューサ**（`lib/recommendationMachine.ts`）に落として自作フックで駆動する。
リデューサは副作用ゼロで、R-19〜R-25 の遷移（特に R-22 の stale 破棄）を **vitest で決定的に**検証できる（DoD に直結）。
SWR は将来「複数入力の比較」「履歴」等でキャッシュ価値が出た時点で再検討する（現時点は YAGNI）。

### 2.2 stale 応答破棄（R-22）— リクエスト世代カウンタ（D2）

- フックは `useRef` の**単調増加カウンタ** `generation` を持つ。`submit` のたびに `++generation` して `myGen` を捕捉。
- `SUBMIT` アクションで state の `generation` を `myGen` に更新。応答（成功/失敗）は `RESOLVED{generation}` /
  `REJECTED{generation}` として **`myGen` を積んで**ディスパッチする。
- リデューサは **`action.generation === state.generation` のときだけ**結果を反映し、**古い世代の応答は捨てる**（R-22）。
- この判定は純関数なので、テストは「`SUBMIT(g1) → SUBMIT(g2) → RESOLVED(g1)`（無視）→ `RESOLVED(g2)`（反映）」を
  リデューサに直接与えて検証でき、**ボタンや DOM を介さない**（§9・§12 の R-20/R-22 両立整理を参照）。
- 補助として、`postRecommendation` に **`AbortController`** を渡し、新規送信時に前リクエストを `abort()` してもよい
  （ネットワーク資源の節約。正しさの担保は世代カウンタが持つので**任意**）。

### 2.3 二重送信防止（R-20）と R-22 の両立（D3）

R-20（in-flight 中は追加送信しない）と R-22（応答前の再送で古い結果を上書きしない）は**同じ状況を逆に扱う**ように
読めるため、責務を層で分けて両立させる:

- **R-20 の機構＝UI の関門**: `status === 'loading'` の間は**送信ボタンを `disabled`**。加えて Smart（page）の
  送信ハンドラ先頭で `if (isLoading) return;` の同期ガードを置き、同一ティックの連打・ダブルクリックで
  リクエストが2本出ないようにする。通常操作では in-flight 中に2本目は発行されない。
- **R-22 の機構＝下層の正しさの網**: フック／リデューサの世代カウンタは、**万一**応答が競合しても最新のみを反映する
  防御的不変条件。ボタン無効化が効く通常 UI では**ユーザー到達不能な経路**だが、リデューサ単体テスト（と後続の
  E2E テストシーム）で overlap を直接ドライブして検証する。ボタンが存在しないリデューサ層で検証するため、
  R-20 のガードと矛盾しない。

---

## 3. 画面・コンポーネント構成（Atomic Design ＋ Smart/Dumb）

`recommendation_view` は1画面。**Smart は `components/pages` の1つだけ**（api を import できる唯一の層）。
それ以外は props のみで描画する Dumb。ファイルは各200行目安・単一責務で分割する。

```
frontend/src/
├── api/                         # backend 呼び出し集約（fetch はここだけ・Smart のみ import 可）
│   ├── client.ts                # apiClient（fetch ラッパ）＋ ApiError
│   ├── recommendations.ts       # DTO 型・postRecommendation()・toFailure()
│   └── useRecommendation.ts     # 取得フック（useReducer + 世代カウンタ + submit）
├── lib/                         # FW 非依存の純関数（vitest 対象・lib-stays-pure）
│   ├── recommendationMachine.ts # State/Action/Failure 型 ＋ reducer ＋ INITIAL_STATE
│   ├── characterKind.ts         # character_kind → 日本語ラベル
│   └── errorMessage.ts          # Failure → 日本語文言/配置（describeFailure）
├── components/
│   ├── atoms/
│   │   ├── SubmitButton.tsx      # 送信ボタン（disabled 制御）
│   │   ├── KindBadge.tsx         # character_kind の視覚区別（R-10）
│   │   └── LoadingIndicator.tsx  # ローディング表示（R-19）
│   ├── molecules/
│   │   ├── PreferenceForm.tsx    # 入力欄＋送信ボタン（value/onChange/onSubmit は props）
│   │   ├── RecommendationRow.tsx # 推薦1件（rank・display_name・KindBadge。similarity 無し）
│   │   └── ErrorNotice.tsx       # 日本語エラー文言の表示（配置は page が決める）
│   ├── organisms/
│   │   └── RecommendationList.tsx# items を rank 順のまま縦に並べる（再ソートしない）
│   └── pages/
│       └── RecommendationPage.tsx# Smart（唯一 api を呼ぶ・状態分岐・入力ローカル state）
└── App.tsx                      # RecommendationPage を描画するだけに置換（§12 G-UI-6）
```

### 各コンポーネントの責務と props（抜粋・実装は別段階）

| コンポーネント | 層 | 責務 | 主な props | api |
| --- | --- | --- | --- | --- |
| `RecommendationPage` | Smart(pages) | 入力ローカル state・`useRecommendation` 呼び出し・状態分岐・R-20 同期ガード | なし | **import 可** |
| `PreferenceForm` | Dumb(mol) | 入力欄＋送信ボタンの表示。値・活性・送信は親から | `value`・`onChange`・`onSubmit`・`canSubmit` | 不可 |
| `SubmitButton` | Dumb(atom) | ボタン表示と `disabled` | `disabled`・`onClick`・`children` | 不可 |
| `RecommendationList` | Dumb(org) | `items` を**与えられた順のまま**縦に並べる。key は `character_id` | `items` | 不可 |
| `RecommendationRow` | Dumb(mol) | 1件の rank・display_name・種別。**similarity を受け取らない/描かない** | `rank`・`displayName`・`kind` | 不可 |
| `KindBadge` | Dumb(atom) | `idol`/`producer` を視覚区別（トークン色＋日本語ラベル） | `kind` | 不可 |
| `ErrorNotice` | Dumb(mol) | 日本語エラー文言のみ表示。`code`/英語 message を受け取らない | `message`（＋任意 `variant`） | 不可 |
| `LoadingIndicator` | Dumb(atom) | ローディング表示 | なし | 不可 |

> **Smart/Dumb の要点**: `RecommendationRow` の props は `rank`・`displayName`・`kind` の**3つだけ**で、
> `similarity` を型として受け取らない。**存在しないものは描画されない**（R-6 を props の構造で担保）。

---

## 4. 状態とデータ取得（UI の状態機械）

### 4.1 状態機械（`lib/recommendationMachine.ts`・純粋）

```text
State =
  | { status: 'initial';  generation }                       // R-23 初期状態
  | { status: 'loading';  generation }                       // R-19 送信中
  | { status: 'success';  generation; items }                // 推薦一覧
  | { status: 'error';    generation; failure }              // エラー表示

Failure =
  | { kind: 'network' }            // 到達失敗（R-16）
  | { kind: 'http'; status }       // backend がエラー status を返した（R-12〜R-15）
  | { kind: 'malformed' }          // 200 だが本文破損・items 欠落（R-17）

Action =
  | { type: 'SUBMIT';   generation }               // 送信開始（page が ++gen して積む）
  | { type: 'RESOLVED'; generation; items }        // 成功応答
  | { type: 'REJECTED'; generation; failure }      // 失敗応答

INITIAL_STATE = { status: 'initial', generation: 0 }
```

遷移規則（リデューサ）:

| 現状態 | アクション | 次状態 | 満たす要件 |
| --- | --- | --- | --- |
| 任意 | `SUBMIT` | `{loading, generation: action.generation}`（**前回の items/error を破棄**） | R-19・R-25 |
| `loading` | `RESOLVED`（`gen` 一致） | `{success, items}` | R-8・R-21・R-24 |
| `loading` | `REJECTED`（`gen` 一致） | `{error, failure}` | R-12〜R-17・R-21 |
| 任意 | `RESOLVED`/`REJECTED`（`gen` **不一致**） | **現状態のまま（破棄）** | **R-22** |

- **R-25**（前回残留なし）は `SUBMIT` が state を `loading` に**丸ごと置換**することで自明に成立する。
- **R-24**（エラー→成功）は `error → SUBMIT → loading → RESOLVED → success` の経路で、成功時に error が消える。
- **R-21**（ローディング解消）は `RESOLVED`/`REJECTED` が必ず非 `loading` へ遷移することで保証。

### 4.2 取得フック（`api/useRecommendation.ts`）

```text
useRecommendation(): { state: State; submit(preference: string): void }

内部:
  const [state, dispatch] = useReducer(reducer, INITIAL_STATE)
  const genRef = useRef(0)
  submit(pref):
    const generation = ++genRef.current
    dispatch({ type: 'SUBMIT', generation })
    postRecommendation(pref)
      .then(res => dispatch({ type: 'RESOLVED', generation, items: res.items }))
      .catch(err => dispatch({ type: 'REJECTED', generation, failure: toFailure(err) }))
```

- フックは**薄い**（副作用の起動と world→Action の翻訳のみ）。判定は全て純粋リデューサ側。
- `toFailure(err)`（api 層）は `ApiError` を `Failure` に翻訳する（`status===0`→`network`、破損マーカー→`malformed`、
  それ以外→`{http, status}`）。**日本語化はしない**（日本語化は lib の `describeFailure`）。

### 4.3 エラー分類ロジックの置き場（D4）

`lib/errorMessage.ts` の純関数 `describeFailure(failure)` が **HTTP クラス → 種別 → 日本語文言＋配置** を決める。
FW 非依存で、`ApiError` にも React にも依存しない（入力は `Failure` 値のみ）。

| `Failure` | 種別 | 配置 | 日本語文言（定型・要点） | 要件 |
| --- | --- | --- | --- | --- |
| `{http, 422}` | 入力起因 | **入力欄の近く** | 「入力内容をご確認のうえ、書き直して…」 | R-12 |
| `{http, 503}` | 一時的に不可 | 全体 | 「ただいま利用できません。時間をおいて再度…」 | R-13 |
| `{http, 504}` | タイムアウト | 全体 | 「時間内に応答がありませんでした。再度お試し…」 | R-14 |
| `{http, 500 / その他 status}` | 想定外 | 全体 | 「想定外のエラーが発生しました…」 | R-15 |
| `{malformed}` | 想定外 | 全体 | 同上（500 と同じ汎用文言） | R-17 |
| `{network}` | 通信断 | 全体 | 「通信に失敗しました。接続をご確認のうえ…」 | R-16 |

- **422 のみ配置が「入力欄の近く」**（R-12）で、page はこの `placement` を見て `ErrorNotice` を入力欄直下に描き、
  **推薦一覧は描かない**（`status==='error'` の間は list を出さない）。
- **R-18**: `describeFailure` の出力は上表の**固定日本語のみ**。`BackendError`（`{code, message}`）は api 層で
  `ApiError`／ログ用途にのみ保持し、**page・Dumc・文言のどこにも渡さない**（`code` は開発者向け保持に留める）。

---

## 5. api 層設計（`src/api/`）

`fetch` は `client.ts` の1箇所のみ。DTO 型は backend 契約 §5 に**厳密一致**。`any` は書かず `unknown`＋絞り込み。

### 5.1 `client.ts`（fetch ラッパ・`ApiError`）

```text
class ApiError extends Error {
  status: number          // HTTP status。ネットワーク到達失敗は 0、本文破損は MALFORMED_STATUS(-1)
  code?: string           // backend の ErrorCode（開発者向け保持のみ・画面に出さない R-18）
  cause?: unknown
}

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''   // 空＝相対パス（§8）

apiClient<T>(endpoint, options): Promise<T>
  - fetch 例外（到達失敗）        → throw new ApiError(0, 'network error', cause)     // R-16
  - !res.ok                       → backend の {code,message} を読み ApiError(res.status, code) // R-12〜15,18
  - res.json() 失敗               → throw new ApiError(MALFORMED_STATUS)               // R-17
```

- **`ApiError` パターン**: HTTP 非 2xx・ネットワーク例外・本文破損を**単一のエラー型に一元変換**する。
- backend のエラー本文 `{code, message}` は `ApiError.code` に**保持**するが、`message`（英語テンプレート）は
  画面表示に使わない。R-18 は「`describeFailure` が固定日本語しか出さない」ことで担保する。

### 5.2 `recommendations.ts`（DTO 型・呼び出し・翻訳）

backend 契約 §5.2/§5.3 に一致（`similarity` は `number` だが UI では未使用）:

```text
type CharacterKind = 'idol' | 'producer'
type RecommendationItemResponse = {
  character_id: string
  display_name: string
  rank: number
  similarity: number          // 契約上存在。UI は保持するが描画しない（R-6）
  character_kind: CharacterKind
}
type RecommendationResponse = { items: RecommendationItemResponse[] }
type BackendError = { code: string; message: string }   // 開発者向け（R-18）

postRecommendation(preference: string): Promise<RecommendationResponse>
  const raw: unknown = await apiClient('/api/recommendations',
                        { method: 'POST', body: JSON.stringify({ preference }) })  // R-1 生値
  // R-17: unknown を絞り込み。items が配列でない/欠落 → ApiError(MALFORMED_STATUS)
  if (!isRecommendationResponse(raw)) throw new ApiError(MALFORMED_STATUS)
  return raw

toFailure(err: unknown): Failure
  ApiError.status === 0              → { kind: 'network' }      // R-16
  ApiError.status === MALFORMED      → { kind: 'malformed' }    // R-17
  ApiError（その他 status）           → { kind: 'http', status } // R-12〜15
```

- `isRecommendationResponse(raw: unknown)` は型ガード（`raw.items` が配列で各要素が5項目を持つ）。**`any` 不使用**。
- **リクエストボディは `{ preference }` に生値をそのまま載せる**（R-1・R-4。UI は trim もしない。§7 参照）。

---

## 6. lib 純関数設計（`src/lib/`・vitest 対象・`lib-stays-pure`）

FW 非依存。`components`/`api`/`canvas` を import しない（型のみの import は depcruise 対象外）。

| モジュール | 関数 | 責務 | 要件 |
| --- | --- | --- | --- |
| `recommendationMachine.ts` | `reducer(state, action)` ／ `INITIAL_STATE` | §4.1 の状態遷移（stale 破棄含む） | R-19・R-21〜R-25 |
| `characterKind.ts` | `characterKindLabel(kind): 'アイドル' \| 'プロデューサー'` | 種別→日本語ラベル | R-7・R-10 |
| `errorMessage.ts` | `describeFailure(failure): { category, message, placement }` | §4.3 のエラー分類 | R-12〜R-18 |

- **`similarity` 整形関数は作らない**（順位のみ表示のため不要。requirements/discovery の決定）。
- `State`/`Action`/`Failure` 型は `recommendationMachine.ts` が所有し、api 層は**型のみ**を import する
  （`import type`・depcruise 非対象）。これで api→lib の実行時依存は生じない。

---

## 7. 入力の扱い（R-1・R-3・R-4）— trim の境界を明確にする

**「送信ボタンの活性判定」と「送信するペイロード」で trim の扱いを分ける**のが要点。

- **活性判定（R-3・UX 補助）**: page が `canSubmit = value.trim().length > 0 && !isLoading` を計算し、
  `SubmitButton.disabled` に渡す。空（前後空白除去後0文字）ならボタン無効・送信しない。
- **送信ペイロード（R-1・R-4）**: `submit(value)` は **trim していない生の `value`** を送る。
  長さ・正規化・空白判定は backend の責務（二重真実を避ける）。
- **R-4 の整合**: `String.prototype.trim()` は幅ゼロ文字を除去しないため、不可視文字のみの入力は
  `trim().length > 0` となりボタンは有効 → 生値のまま送信 → backend が 422 を返す → §4.3 で入力欄近くに提示。
- **入力保持（R-1 補足・discovery 決定）**: 入力ローカル state は成功・エラー後も**クリアしない**（保持）。
  localStorage 等への**永続化はしない**（リロードで揮発）。

---

## 8. Vite proxy 設定方針（D7）

`vite.config.ts` の `server.proxy` で `/api` を backend（uvicorn 既定 `http://localhost:8000`）へ転送する。
backend は無改修（CORS を足さない）。本番は同一オリジン配信で相対パスがそのまま効く。

```text
server: { proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: true } } }
```

- `VITE_API_BASE_URL` は**空**（未設定）。`client.ts` の `BASE_URL = '' ` により `/api/recommendations` は
  相対パスとなり、dev では Vite proxy 経由、本番では同一オリジンへ届く。
- backend ポート `8000` は uvicorn 既定に合わせた**決め打ち**（§12 G-UI-5 で妥当性を確認）。

---

## 9. テスト戦略（vitest・DoD 範囲）

`frontend-architecture` のテスト層に沿う。**@e2e は本タスクで実装しない**が、`data-testid` とテストシーム
（stale の overlap を外から起こす口）を後続配線が使える形で設計しておく。

| 層 | 対象 | 手段 | 主に検証する要件 |
| --- | --- | --- | --- |
| 1. 純ロジック | `lib/recommendationMachine`・`characterKind`・`errorMessage` | 入出力（モック不要） | R-12〜R-25 の分岐核 |
| 2. Dumb | `RecommendationList`・`RecommendationRow`・`KindBadge`・`ErrorNotice`・`SubmitButton`・`LoadingIndicator`・`PreferenceForm` | props を渡し描画・発火を検証（testid） | R-2・R-3・R-5〜R-11・R-19 |
| 3. フック | `useRecommendation` | `vi.mock` で `postRecommendation`（fetch 層）を置換し分岐を検証 | R-1・R-16・R-17・R-20〜R-25 |
| 4. Smart | `RecommendationPage` | `vi.mock` でフックを置換し、状態→表示の繋ぎ込みを検証 | R-12・R-19・R-23〜R-25 |

**難所シナリオのシーム設計**:

- **R-16（通信断）**: フックテストで `postRecommendation` を `throw new ApiError(0)` にモック → `toFailure` が
  `{network}` → `describeFailure` が通信断文言。**backend エラー（http）と別文言**であることを assert。
- **R-17（破損レスポンス）**: `apiClient` を `items` 欠落 JSON で解決させ、`isRecommendationResponse` が false →
  `ApiError(MALFORMED)` → `{malformed}` → 汎用文言。**握りつぶさず error 状態に落ちる**ことを assert。
- **R-22（stale）**: **リデューサ単体**で `SUBMIT(g1) → SUBMIT(g2) → RESOLVED(g1)`（無視）→ `RESOLVED(g2)`（反映）を
  検証（純関数・DOM 不要）。フックレベルでも `postRecommendation` の解決順を制御し、最新のみ反映を確認。
- **R-20（連打）**: Dumb テストで `SubmitButton` が `disabled` のときクリックしてもハンドラが発火しないこと、
  page テストで `isLoading` 中の再送ガードを確認。E2E（後続）は「連打で1本」をテストシームで観測する。

---

## 10. 依存追加の是非

| ライブラリ | 判断 | 備考 |
| --- | --- | --- |
| **SWR** | **導入しない**（D1） | キャッシュ/再検証の価値が無い非冪等 POST。自作フック＋純粋リデューサで代替 |
| **@testing-library/react** ＋ `jsdom` ＋ `@testing-library/jest-dom` | **導入する（devDependencies）** | Dumb/フックの vitest に必須。vitest 設定に `environment: 'jsdom'` を追加 |
| **Tailwind CSS** ＋ `tailwind.config` | **導入する（推奨・要ゲート）** | `design` スキルの方針。R-10 の種別区別色・R-11 の折返しをトークンで（§12 G-UI-2） |
| **playwright / playwright-bdd** | **導入しない** | `@e2e` 配線は別タスク（DoD 外） |

追加は **frontend root で `npm install`**（グローバル `-g` 禁止・lockfile をコミット）。品質ゲート
（eslint/prettier/tsc strict/build）は緑に保つ。抑止コメント（`eslint-disable`/`@ts-ignore`）で回避しない。

---

## 11. 要件 ↔ 設計 トレーサビリティ（R-1〜R-25・全件）

| 要件 | 設計要素（コンポーネント / フック / lib / api） | 主な `data-testid` | 節 |
| --- | --- | --- | --- |
| **R-1** | `postRecommendation` が生値を `{preference}` に載せて送信（trim しない） | `recommendation-preference-input`・`recommendation-submit-button` | 5.2・7 |
| **R-2** | `PreferenceForm` の textarea に自然文プレースホルダ・選択肢一覧を出さない | `recommendation-preference-input` | 3・7 |
| **R-3** | page の `canSubmit = value.trim().length>0` → `SubmitButton.disabled` | `recommendation-submit-button` | 7 |
| **R-4** | `submit(value)` が生値送信（活性判定の trim と送信を分離） | `recommendation-preference-input` | 7 |
| **R-5** | `RecommendationList` が `items` を**与えられた順のまま**縦に並べる | `recommendation-list`・`recommendation-list-item` | 3・4.1 |
| **R-6** | `RecommendationRow` の props は rank/name/kind の3つ。`similarity` を型として持たない | `recommendation-list-item` | 3 |
| **R-7** | `RecommendationRow` が display_name ＋ `KindBadge`（`characterKindLabel`） | `recommendation-item-name-display`・`recommendation-item-kind-display` | 3・6 |
| **R-8** | `RecommendationList` が全 `items` を key=`character_id` で描画（増減なし） | `recommendation-list-item` | 3 |
| **R-9** | UI で sort/filter しない（backend の `rank` 順を保持） | `recommendation-list` | 3・4.1 |
| **R-10** | `KindBadge` が `idol`/`producer` をトークン色＋ラベルで視覚区別 | `recommendation-item-kind-display` | 3・10 |
| **R-11** | `RecommendationRow` の名前を折返し（`break-words`）で全表示 | `recommendation-item-name-display` | 3・10 |
| **R-12** | `describeFailure({http,422})`→placement=入力欄近く・list 非表示 | `recommendation-input-error-message` | 4.3 |
| **R-13** | `describeFailure({http,503})`→一時不可の日本語 | `recommendation-error-message` | 4.3 |
| **R-14** | `describeFailure({http,504})`→タイムアウトの日本語 | `recommendation-error-message` | 4.3 |
| **R-15** | `describeFailure({http,500/その他})`→汎用の日本語 | `recommendation-error-message` | 4.3 |
| **R-16** | `apiClient` 到達失敗→`ApiError(0)`→`{network}`→通信断の日本語 | `recommendation-error-message` | 5.1・4.3 |
| **R-17** | `isRecommendationResponse` false→`ApiError(MALFORMED)`→`{malformed}`→汎用 | `recommendation-error-message` | 5.2・4.3 |
| **R-18** | `describeFailure` は固定日本語のみ。`code`/英語 message は `ApiError` に保持し非表示 | （表示に現れない） | 4.3・5.1 |
| **R-19** | `status==='loading'`→`LoadingIndicator` | `recommendation-loading-display` | 4.1・3 |
| **R-20** | `SubmitButton.disabled`（loading 中）＋ page の in-flight 同期ガード | `recommendation-submit-button` | 2.3・7 |
| **R-21** | reducer `RESOLVED`/`REJECTED` が必ず非 loading へ | `recommendation-loading-display`（消える） | 4.1 |
| **R-22** | reducer の世代一致判定（不一致は破棄） | （テストシームで観測） | 2.2・4.1 |
| **R-23** | `INITIAL_STATE.status==='initial'`→初期メッセージ | `recommendation-initial-display` | 4.1・3 |
| **R-24** | `error → SUBMIT → RESOLVED → success`（error 消え list 出る） | `recommendation-error-message`→`recommendation-list` | 4.1 |
| **R-25** | `SUBMIT` が state を loading に丸ごと置換（前回 items/error 破棄） | 全 testid の入れ替わり | 4.1 |

**確認: R-1〜R-25（25件）すべてが上表に現れる。欠番・重複なし。**

### 11.1 `data-testid` 計画（命名規約 `[コンテキスト]-[役割]-[要素種別]`・ケバブ）

コンテキスト接頭辞は **`recommendation-`** で名前空間を切る。

| testid | 要素 | シナリオ観測点 |
| --- | --- | --- |
| `recommendation-preference-input` | 入力 textarea | @R-1・@R-2・@R-4 |
| `recommendation-submit-button` | 送信ボタン | @R-1・@R-3・@R-20 |
| `recommendation-initial-display` | 初期状態表示 | @R-23 |
| `recommendation-loading-display` | ローディング表示 | @R-19・@R-21 |
| `recommendation-list` | 一覧コンテナ（ul） | @R-5・@R-8・@R-9・@R-24 |
| `recommendation-list-item` | 各項目（li） | @R-5・@R-7・@R-8・@R-11 |
| `recommendation-item-rank-display` | 順位 | @R-5 |
| `recommendation-item-name-display` | display_name | @R-7・@R-11 |
| `recommendation-item-kind-display` | 種別バッジ | @R-7・@R-10 |
| `recommendation-input-error-message` | 入力欄近くのエラー（422） | @R-12・@R-25 |
| `recommendation-error-message` | 全体エラー（503/504/500/通信断/破損） | @R-13〜@R-17・@R-24 |

- **各 acceptance シナリオがこれらの testid で観測できる**ようにする（後続の playwright-bdd が `getByTestId` で参照）。
- スタイル（色・余白）は testid に依存させない → 見た目を変えてもテストが壊れない。

---

## 12. 人間ゲート向けの論点・リスク

> **決定はこの節に追記して記録する。**

### 判断を求めたい論点

| # | 論点 | 選択肢 | 起草時の推奨 |
| --- | --- | --- | --- |
| **G-UI-1** | **SWR を導入するか** | (a) 導入しない・自作フック＋純粋リデューサ (b) `useSWRMutation` を導入 | **(a)**。非冪等 POST でキャッシュ/再検証の価値が無く、R-22/R-20 は結局明示実装が要る。純粋リデューサ化で vitest 検証が容易（§2.1） |
| **G-UI-2** | **Tailwind を導入するか**（R-10 種別区別色・R-11 折返しの styling） | (a) Tailwind＋トークン導入（`design` 方針） (b) 素の CSS/CSS Modules で最小 (c) styling 最小・目視 | **(a)**。プロジェクト初の UI であり `design` スキルがトークン運用を規定。役割トークン（primary/surface/text/muted・種別色 idol/producer）を `tailwind.config` に定義。testid は styling 非依存に保つ |
| **G-UI-3** | **エラー分類（status→日本語）の置き場** | (a) `lib/` 純関数 `describeFailure` (b) api 層 (c) page 内 | **(a)**。FW 非依存で分岐網羅が vitest で容易。`lib-stays-pure` と整合（§4.3） |
| **G-UI-4** | **stale 破棄（R-22）の実装方式** | (a) リクエスト世代カウンタ（純粋リデューサ判定）＋任意 AbortController (b) AbortController のみ (c) SWR の解決順に委譲 | **(a)**。(b) は abort 後の resolve/reject 競合を型で保証しにくい。(a) は判定が純関数で決定的にテストできる（§2.2）。R-20 との両立は §2.3 |
| **G-UI-5** | **Vite proxy の対象パス・backend ポート決め打ち** | (a) `/api`→`localhost:8000`（uvicorn 既定） (b) ポートを env で可変に | **(a)**。dev 既定に合わせ最小構成。将来 (b) が要れば `VITE_API_BASE_URL` ではなく proxy target を env 化（§8） |
| **G-UI-6** | **既存 `App.tsx`/scaffold の置き換え** | (a) `App.tsx` を `RecommendationPage` 描画に置換・空 `api/`/`components/` を本設計の構成で埋める (b) 別ページを新設し App は残す | **(a)**。scaffold（`<h1>` のみ）は差し替え前提の骨組み。`canvas/` は本 feature で不使用（`.gitkeep` のまま） |
| **G-UI-7** | **一覧コンテナの testid 命名**（`recommendation-list` vs `-list-container`） | (a) `recommendation-list`（reference-impl 準拠） (b) `-list-container`（規約サフィックス厳守） | **(a)**。reference-impl の `notes-list` 前例に合わせ簡潔に。項目は `-list-item` |
| **G-UI-8** | **422 エラーの testid を全体エラーと分けるか** | (a) 分ける（`-input-error-message` / `-error-message`） (b) 単一 testid＋配置属性 | **(a)**。R-12 の「入力欄の近く」を E2E が配置ごと観測でき、シナリオ写像が明瞭（§11.1） |

### ゲートでの決定（記録）

人間ゲートにて **G-UI-1〜G-UI-8 のすべてを起草時の推奨どおり (a) で決定**した
（G-UI-2 の Tailwind 導入は人間が明示的に選択）。

| # | 決定 | 実装への含意 |
| --- | --- | --- |
| **G-UI-1** | (a) SWR を**導入しない**。自作フック `useRecommendation` ＋ 純粋リデューサ | 依存追加なし。状態遷移を `lib/recommendationMachine.ts` に閉じ vitest で検証（§2.1・4.1） |
| **G-UI-2** | (a) **Tailwind ＋ デザイントークンを導入**する | frontend root で npm 導入。役割トークン（primary/surface/text/muted・種別色 idol/producer）を `tailwind.config` に定義。`design` スキルに従う。testid は styling 非依存（§10・11.1） |
| **G-UI-3** | (a) エラー分類は `lib/` 純関数 `describeFailure` | FW 非依存・分岐網羅を vitest で（§4.3・6） |
| **G-UI-4** | (a) stale 破棄はリクエスト世代カウンタ（純粋リデューサ判定）＋任意 AbortController | 判定を純関数化し決定的にテスト（§2.2）。R-20 とは §2.3 で層分離 |
| **G-UI-5** | (a) Vite proxy `/api`→`http://localhost:8000`（uvicorn 既定） | `VITE_API_BASE_URL` は空（相対パス）。将来ポート可変が要れば proxy target を env 化（§8） |
| **G-UI-6** | (a) 既存 `App.tsx` を `RecommendationPage` 描画に置換 | 空 `api/`・`components/` を本設計の構成で埋める。`canvas/` は本 feature 不使用（`.gitkeep` のまま）（§3） |
| **G-UI-7** | (a) 一覧コンテナの testid は `recommendation-list` | reference-impl 準拠。項目は `-list-item`（§11.1） |
| **G-UI-8** | (a) 422 エラーの testid を全体エラーと分ける | `-input-error-message` / `-error-message`。R-12 の配置を E2E が観測可能（§11.1） |

### リスク

| # | リスク | 影響 | 緩和 |
| --- | --- | --- | --- |
| **K-UI-1** | **R-20 と R-22 が一見矛盾**（in-flight 遮断 vs 応答前再送の許容） | 実装方針がぶれる | §2.3 で層分離: R-20＝ボタン無効（UI 関門）、R-22＝世代カウンタ（下層の網・リデューサ単体でテスト）。R-22 は通常 UI ではユーザー到達不能な防御的不変条件 |
| **K-UI-2** | **`similarity` が DTO に存在**（`number`）し、うっかり描画され R-6 違反 | 核心要件の破れ | `RecommendationRow` の props に `similarity` を**含めない**（型で締め出す）。Dumb テストで「数値が DOM に出ない」を assert |
| **K-UI-3** | **backend ポート/proxy のずれ** | dev で全リクエスト失敗（→ 通信断表示） | proxy target を1箇所（`vite.config.ts`）に集約。手動目視（DoD）で疎通確認。ポート変更時は env 化（G-UI-5(b)） |
| **K-UI-4** | **React 19 StrictMode の二重実行** | dev で送信が2回走る誤解 | `submit` は effect でなく**イベント発火**なので二重実行対象外。世代カウンタが仮に競合しても最新のみ反映 |
| **K-UI-5** | **`isRecommendationResponse` の甘い絞り込み** | 破損レスポンス（NaN・型不正）を success 扱い | items が配列かつ各要素が5項目・`character_kind` が `idol/producer` を検査。R-17 のフックテストで破損ケースを固定 |
| **K-UI-6** | **Tailwind 導入がゲート未承認のまま実装着手** | styling 手戻り | G-UI-2 決定まで styling は最小化し、ロジック層（api/lib/reducer/Dumb 構造）を先に固める（内側から build） |

### specify への差し戻しが必要な点

**現時点では無し。** R-1〜R-25 はすべて設計要素へ写像でき、新しい Gherkin・要件を要する穴は無い。
backend 契約（0001 §5）は変更せず、UI はそれに従うのみ。
