# 推薦 UI（Recommendation UI・最小 Web UI）（Tasks）

Status: Approved

入力: `specs/0002-recommendation-ui/design.md`（Status: Approved・§12 に G-UI-1〜8 を全て (a) で決定・Tailwind 導入確定）
受け入れ基準: `specs/0002-recommendation-ui/acceptance.feature`（**27シナリオ・全て `@e2e`**。`@backend` は無い）
要件: `specs/0002-recommendation-ui/requirements.md`（R-1〜R-25）
スタック: `.claude/profiles/python-fastapi/profile.yml`（frontend = React 19 + Vite 6 + TS strict / `test_cmd` = vitest / `package_manager` = npm）
接続先 backend 契約: `specs/0001-preference-recommendation/design.md` §5（**変更不可**）

---

## 0. 進め方の前提

### 0.1 この feature の特殊性（ビルド順の読み替え）

backend の内側4層（domain / application / infrastructure / adapters）は **feature 0001 で実装済み・本 feature では一切変更しない**。
したがって「Clean Architecture の内側から積む」を **frontend 内部の依存順**に読み替える:

```
enabling（依存追加・テスト環境・proxy）
  → lib（src/lib：FW 非依存の純関数・型の所有者）        ← 依存ゼロ・最内
  → api（src/api：fetch 集約・DTO・翻訳。lib の型を import type）
  → components/Dumb（atoms → molecules → organisms：props で描画・testid 付与）
  → api/useRecommendation（取得フック：useReducer + 世代カウンタ）
  → components/pages/RecommendationPage（Smart：唯一 api を呼ぶ・状態分岐）
  → App.tsx 結線（G-UI-6）
  → styling（Tailwind トークン・testid 非依存）
  → 実 backend への手動接続・目視確認（DoD の締め）
```

> **フック（`src/api/useRecommendation.ts`）を Dumb より後に置く理由**: フックは reducer（lib）と
> `postRecommendation`（api）に依存し、Smart page はフックと Dumb 群の両方に依存する。
> 依存が下から積み上がるため、純関数 → api → Dumb → フック → Smart の順で red→green できる。

### 0.2 TDD の型（すべての実装タスク共通）

1. **red** — 対象の振る舞いを表す vitest を先に書き、失敗を確認する。
2. **green** — 最小実装で通す。
3. **refactor** — 品質ゲートを緑に保ったまま整える。

### 0.3 テストは vitest（`@e2e` の配線は本 feature 外）

- 本 feature の DoD は **vitest**（Dumb・`lib/` 純関数・状態機械リデューサ・取得フックの分岐）が green
  ＋ **実 backend に手動接続して目視確認**まで。**`@e2e`（playwright-bdd）の配線は別タスク**（`profile.yml` の
  `e2e_cmd` は未配線・playwright は導入しない）。
- ただし `data-testid` は design §11.1 のとおり**最初から付与**する（後続の playwright-bdd が
  `getByTestId` で状態を観測できるようにする土台）。テストは testid で観測し、テキスト・DOM 構造に依存させない。
- 各実装タスクは「**どの `@R-x` シナリオの振る舞いを vitest で検証するか**」を明記する（下表の「対象シナリオ」）。
  `@e2e` シナリオそのものは本 feature では実行しない。シナリオ参照は**シナリオ名＋`@R-x`**で行う（`.feature` の行番号は使わない）。

### 0.4 スコープ境界（厳守）

- **frontend のみ**を触る。backend は無改修（CORS も足さない。dev 接続は Vite proxy に閉じる）。
- 依存追加は **frontend root で `npm install` のみ**（グローバル `-g` 禁止・`package-lock.json` をコミット）。
- 品質ゲート（eslint / prettier / tsc strict / build / depcruise `arch:check`）を**緩める変更をしない**。
  抑止コメント（`eslint-disable` / `@ts-ignore` / `// @ts-expect-error`）で回避しない。`any` を書かない（`unknown`＋絞り込み）。
- `fetch(` は `src/api/client.ts` の1箇所のみ（profile `forbidden_patterns.outside_api_dir`）。
- `canvas/` は本 feature 不使用（`.gitkeep` のまま。G-UI-6）。

---

## 1. タスク一覧

各タスクの「完了条件」は、特記なき限り **対象 vitest が green ＋ `npm run typecheck` / `npm run lint` /
`npm run format:check` / `npm run arch:check` が緑**を含む（`build` は結線・styling 段で確認）。

### Phase 0 — enabling（対象シナリオ無し・後続依存を明記）

#### T1. テスト環境（@testing-library/react + jsdom）を整備
- **内容**: frontend root で devDependencies を追加: `@testing-library/react`・`@testing-library/dom`・
  `@testing-library/user-event`・`@testing-library/jest-dom`・`jsdom`。`vite.config.ts` に vitest の
  `test` ブロックを追加（`environment: 'jsdom'`・`globals: true`・`setupFiles`）。setup ファイル
  （例 `src/test/setup.ts`）で `@testing-library/jest-dom` を import。`tsconfig` の `types` に必要なら
  `vitest/globals` を追加（strict・`noUnusedLocals` を壊さない範囲で）。
- **依存**: なし（最初に行う）。
- **対象シナリオ**: なし（**後続 T4〜T13 の全 vitest がこの環境に依存**）。
- **完了条件**: `npm run test -- --passWithNoTests` が jsdom 環境で起動する／`npm run typecheck`・`lint`・
  `format:check` が緑／`package-lock.json` がコミットされる。

#### T2. Tailwind + PostCSS 導入とデザイントークン定義（G-UI-2）
- **内容**: frontend root で `tailwindcss`・`postcss`・`autoprefixer` を devDependencies に追加。
  `tailwind.config`（`content` に `index.html` と `src/**/*.{ts,tsx}`）と `postcss.config` を作成。
  **役割トークン**を `tailwind.config` の `theme.extend` に定義: `primary` / `surface` / `text` / `muted`、
  **種別色** `idol` / `producer`（R-10 の視覚区別用）。`src/index.css` に `@tailwind base/components/utilities`
  を置き、`main.tsx` から import。`design` スキル（トークン運用・マジック値禁止）に従う。
- **依存**: なし（T1 と並行可）。
- **対象シナリオ**: なし（**T15 styling がこの設定に依存**。R-10 種別色・R-11 折返しユーティリティ）。
- **完了条件**: `npm run build` が Tailwind 込みで通る／トークンが `tailwind.config` に集約（コンポーネントに
  マジック色を散らさない）／`lint`・`format:check` 緑。**注**: 具体のトークン値は §3 の論点 G-T2 を参照。

#### T3. Vite proxy 設定（D7・G-UI-5）
- **内容**: `vite.config.ts` に `server.proxy` を追加: `'/api'` → `target: 'http://localhost:8000'`・
  `changeOrigin: true`。`VITE_API_BASE_URL` は**空**（相対パス）＝ `client.ts` の `BASE_URL = ''`。
- **依存**: なし。
- **対象シナリオ**: なし（**T16 目視の疎通がこれに依存**）。
- **完了条件**: `npm run build` 緑／proxy 設定が `vite.config.ts` の1箇所に集約（K-UI-3）。

### Phase 1 — lib 純関数（`src/lib/`・FW 非依存・vitest 対象・`lib-stays-pure`）

#### T4. `recommendationMachine.ts`（状態機械リデューサ・型の所有者）
- **内容**: `State` / `Action` / `Failure` 型・`INITIAL_STATE`・`reducer(state, action)` を実装（design §4.1）。
  `SUBMIT` は state を `loading` に丸ごと置換（前回 items/error 破棄）。`RESOLVED`/`REJECTED` は
  **`action.generation === state.generation` のときだけ**反映し、不一致は現状態を返す（stale 破棄）。
- **依存**: T1。
- **対象シナリオ**:
  - 「応答を受け取るとローディングが解消する」`@R-21`（`RESOLVED`/`REJECTED` が必ず非 loading へ）
  - 「応答前に再送すると古い応答が新しい結果を上書きしない」`@R-22`（`SUBMIT(g1)→SUBMIT(g2)→RESOLVED(g1)` 無視 →`RESOLVED(g2)` 反映）
  - 「初回表示は初期状態と分かる」`@R-23`（`INITIAL_STATE.status==='initial'`）
  - 「エラー状態から成功へ遷移するとエラーが消え一覧が出る」`@R-24`（`error→SUBMIT→RESOLVED→success`）
  - 「成功後に 422 経路へ戻ると前回の一覧が残らない」`@R-25`／「エラー後に再送すると前回のエラーがクリアされる」`@R-25`（`SUBMIT` 置換）
  - （送信中はローディング `@R-19` の loading 遷移核も本タスクで）
- **完了条件**: reducer の全遷移（§4.1 の表・特に世代不一致破棄）を入出力テストで網羅（DOM 不要）／`arch:check` で lib が
  `components/api/canvas` へ依存しないこと／typecheck・lint 緑。

#### T5. `characterKind.ts`（種別→日本語ラベル）
- **内容**: `characterKindLabel(kind: 'idol' | 'producer'): 'アイドル' | 'プロデューサー'` を実装。
- **依存**: T1。
- **対象シナリオ**: 「各項目に表示名とキャラクター種別が表示される」`@R-7`／「アイドルとプロデューサーが視覚的に区別できる」`@R-10`（ラベル核。色は T15）。
- **完了条件**: 両種別の写像を検証／型で網羅（`character_kind` は union）／typecheck・lint 緑。

#### T6. `errorMessage.ts`（`describeFailure`・エラー分類）
- **内容**: `describeFailure(failure: Failure): { category, message, placement }` を実装（design §4.3 の表）。
  422→`placement: 入力欄近く`、503/504/500/その他 http・`malformed`・`network`→`placement: 全体`。
  文言は**固定日本語のみ**（`code`・英語 message を受け取らない・出さない＝R-18）。`Failure` 型は T4 から `import type`。
- **依存**: T1・T4（`Failure` 型）。
- **対象シナリオ**:
  - 「422 は入力を直すよう促す日本語を入力欄の近くに出す」`@R-12`（placement 判定）
  - 「503 は一時的に利用できない旨と再試行を促す」`@R-13`／「504 は…」`@R-14`／「500 は…汎用」`@R-15`
  - 「通信断は backend エラーと区別して通信失敗を伝える」`@R-16`（network 文言が http と別）
  - 「200 でも本文が壊れていれば想定外エラーへ落とす」`@R-17`（malformed→汎用文言）
  - 「エラー表示に backend の内部詳細を出さない」`@R-18`（固定日本語のみ・code を出さない）
- **完了条件**: `Failure` の全分岐（http 422/503/504/500/その他・malformed・network）と placement を網羅／
  network≠http・malformed=500 汎用文言を assert／`arch:check`（lib 純粋）・typecheck・lint 緑。

### Phase 2 — api 層（`src/api/`・fetch 集約・`api-is-not-ui` / `only-pages-import-api`）

#### T7. `client.ts`（fetch ラッパ・`ApiError`）
- **内容**: `ApiError`（`status`・任意 `code`・`cause`）・`MALFORMED_STATUS = -1`・`BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''`・
  `apiClient<T>(endpoint, options)` を実装（design §5.1）。fetch 例外→`ApiError(0)`（R-16）／`!res.ok`→backend の
  `{code,message}` を読み `ApiError(res.status, code)`（`code` は保持のみ・画面に出さない R-18）／`res.json()` 失敗→`ApiError(MALFORMED_STATUS)`（R-17）。
- **依存**: T1。
- **対象シナリオ**（本タスクは api 内部挙動を単体で検証。UI 観測は下流）:
  - 「通信断は backend エラーと区別して通信失敗を伝える」`@R-16`（到達失敗→`ApiError(0)`）
  - 「200 でも本文が壊れていれば想定外エラーへ落とす」`@R-17`（json 失敗→`ApiError(MALFORMED)`）
  - 「エラー表示に backend の内部詳細を出さない」`@R-18`（`code` は `ApiError.code` に保持のみ）
- **完了条件**: `fetch` をモックして3経路（到達失敗・非2xx・本文破損）を検証／`fetch(` は本ファイルのみ（`arch:check` /
  profile `outside_api_dir`）／`any` 不使用（`unknown`＋絞り込み）／typecheck・lint 緑。

#### T8. `recommendations.ts`（DTO 型・`postRecommendation`・`isRecommendationResponse`・`toFailure`）
- **内容**: backend 契約 §5 に厳密一致の DTO 型（`RecommendationItemResponse` は5項目・`similarity` は保持のみ）・
  `RecommendationResponse`・`BackendError`・型ガード `isRecommendationResponse(raw: unknown)`（items が配列で各要素5項目・
  `character_kind` が `idol/producer`）・`postRecommendation(preference)`（**生値**を `{preference}` に載せ送信・trim しない R-1/R-4）・
  `toFailure(err): Failure`（status 0→network・MALFORMED→malformed・その他→`{http,status}`）。`Failure` 型は T4 から `import type`
  （`verbatimModuleSyntax` により型は必ず `import type`。depcruise 対象外＝実行時 api→lib 依存を生じさせない）。
- **依存**: T4（`Failure` 型）・T7（`apiClient`・`ApiError`）。
- **対象シナリオ**:
  - 「UI は空白・長さ・正規化を判定せず入力をそのまま送信する」`@R-4`（`postRecommendation` が生値送信・trim なし）
  - 「自然文の好み入力を送信すると推薦一覧が表示される」`@R-1`（生値を `{preference}` に載せる部分）
  - 「200 でも本文が壊れていれば…」`@R-17`（`isRecommendationResponse` false→`ApiError(MALFORMED)`）
  - 「通信断は…区別して…」`@R-16`（`toFailure` の network 分類）
- **完了条件**: 生値送信（trim しない）・型ガードの真偽（正常/欠落/型不正・K-UI-5）・`toFailure` の全分岐を検証／
  `any` 不使用・`import type` 使用／`arch:check`（api が UI/canvas へ依存しない）・typecheck・lint 緑。

### Phase 3 — Dumb コンポーネント（`src/components/{atoms,molecules,organisms}`・props で描画・testid 付与）

#### T9. atoms（`SubmitButton` / `KindBadge` / `LoadingIndicator`）
- **内容**:
  - `SubmitButton`（`disabled`・`onClick`・`children`）testid `recommendation-submit-button`。`disabled` 時はクリックでハンドラ発火しない。
  - `KindBadge`（`kind`）testid `recommendation-item-kind-display`。`characterKindLabel`（T5）でラベル表示（色は T15）。
  - `LoadingIndicator`（props 無し）testid `recommendation-loading-display`。
- **依存**: T1・T5（KindBadge）。
- **対象シナリオ**:
  - 「送信ボタンを連打してもリクエストは1本だけ」`@R-20`（`disabled` 時にクリックしても発火しない Dumb 検証）
  - 「アイドルとプロデューサーが視覚的に区別できる」`@R-10`（KindBadge がラベルで種別を表す。色は T15）
  - 「送信中はローディングが表示される」`@R-19`（LoadingIndicator が testid 付きで描画）
- **完了条件**: 各 atom の描画・testid・`disabled` 挙動を `@testing-library/react` で検証／`arch:check`（components が api へ依存しない）・typecheck・lint 緑。

#### T10. molecules（`PreferenceForm` / `RecommendationRow` / `ErrorNotice`）
- **内容**:
  - `PreferenceForm`（`value`・`onChange`・`onSubmit`・`canSubmit`）。textarea testid `recommendation-preference-input`・
    自然文プレースホルダ・**選択肢一覧を出さない**。`SubmitButton.disabled = !canSubmit`。
  - `RecommendationRow`（**`rank`・`displayName`・`kind` の3つのみ**・`similarity` を型として受け取らない K-UI-2）。
    testid `recommendation-list-item`／内部 `recommendation-item-rank-display`・`recommendation-item-name-display`・`recommendation-item-kind-display`。
    名前は折返し（`break-words`・R-11。ユーティリティ適用は本タスクで骨組み、色/余白は T15）。
  - `ErrorNotice`（`message`・任意 `variant`）。**`code`・英語 message を受け取らない**（R-18）。配置は page が決める。
    testid は用途別に `recommendation-input-error-message`（422）/`recommendation-error-message`（その他）を page から使い分ける（本タスクは両 variant を描画可能に）。
- **依存**: T1・T9（SubmitButton・KindBadge）。
- **対象シナリオ**:
  - 「入力欄は自由記述だと分かるプレースホルダを示す」`@R-2`（プレースホルダ・選択肢一覧なし）
  - 「僅差の類似度でも数値を出さないので差が誇張されない」`@R-6`／「類似度が負値のキャラクターがいても表示は破綻しない」`@R-6`
    （RecommendationRow の props に `similarity` が無く、数値が DOM に一切出ないことを assert）
  - 「各項目に表示名とキャラクター種別が表示される」`@R-7`（display_name＋KindBadge）
  - 「表示名が長い・特殊文字を含んでもレイアウトが崩れない」`@R-11`（折返しで全表示。骨組み）
  - 「エラー表示に backend の内部詳細を出さない」`@R-18`（ErrorNotice が message のみ受け取り code を持たない）
- **完了条件**: プレースホルダ／選択肢なし／`similarity` が DOM に出ない（数値の非表示を明示 assert・K-UI-2）／
  長い名前・特殊文字でも全項目描画／ErrorNotice が code を受け取らない、を検証／`arch:check`・typecheck・lint 緑。

#### T11. organisms（`RecommendationList`）
- **内容**: `RecommendationList`（`items`）。**与えられた順のまま**縦に並べる（再ソート・絞り込みしない）。
  key は `character_id`。testid `recommendation-list`（ul）・各項目は `RecommendationRow`（`recommendation-list-item`）。
- **依存**: T1・T10（RecommendationRow）。
- **対象シナリオ**:
  - 「推薦一覧は rank 昇順で1位を最上部に縦に並べる」`@R-5`（与えられた順を保持・rank1 が最上部）
  - 「成功時は返った全件を欠落も重複もなく表示する」`@R-8`（全 items を key=character_id で描画・件数一致）
  - 「表示順は backend の rank と一致し UI で再ソートしない」`@R-9`（入力順＝表示順・sort しない）
- **完了条件**: 与えた items の件数・順序・key の一意性を検証（並べ替えない）／`arch:check`・typecheck・lint 緑。

### Phase 4 — 取得フック（`src/api/useRecommendation.ts`）

#### T12. `useRecommendation`（`useReducer` + 世代カウンタ + `submit`）
- **内容**: `useRecommendation(): { state, submit(preference) }` を実装（design §4.2）。`useReducer(reducer, INITIAL_STATE)`・
  `genRef` 単調増加・`submit` で `++gen` を捕捉し `SUBMIT` → `postRecommendation` の解決/失敗を **`generation` を積んで**
  `RESOLVED`/`REJECTED` にディスパッチ。失敗は `toFailure(err)` で `Failure` に翻訳。フックは薄く保つ（判定は reducer）。
  補助の `AbortController` は任意（正しさは世代カウンタが担保）。
- **依存**: T4（reducer）・T8（`postRecommendation`・`toFailure`）。
- **対象シナリオ**（`vi.mock` で `postRecommendation` を置換し分岐検証）:
  - 「自然文の好み入力を送信すると推薦一覧が表示される」`@R-1`（resolve→state が success・items 反映）
  - 「通信断は backend エラーと区別して…」`@R-16`（`throw ApiError(0)`→`{network}`）
  - 「200 でも本文が壊れていれば…」`@R-17`（malformed→error 状態に落ちる・握りつぶさない）
  - 「送信ボタンを連打してもリクエストは1本だけ」`@R-20`（loading 中の submit で `postRecommendation` が2回呼ばれない — page ガードと併せ確認）
  - 「応答を受け取るとローディングが解消する」`@R-21`
  - 「応答前に再送すると古い応答が新しい結果を上書きしない」`@R-22`（解決順を制御し最新のみ反映）
  - 「エラー状態から成功へ遷移すると…」`@R-24`／「…前回の一覧が残らない」`@R-25`（連続 submit の反映）
- **完了条件**: `postRecommendation` をモックし resolve/reject/stale overlap の各分岐で state 遷移を検証（`@testing-library/react`
  の `renderHook`・`act`）／`arch:check`（api 内での依存方向）・typecheck・lint 緑。

### Phase 5 — Smart page（`src/components/pages/RecommendationPage.tsx`）

#### T13. `RecommendationPage`（Smart・唯一 api を呼ぶ）
- **内容**: 入力ローカル state（成功・エラー後もクリアしない・§7）・`useRecommendation` 呼び出し・
  `canSubmit = value.trim().length > 0 && !isLoading`（R-3）・送信ハンドラ先頭で `if (isLoading) return;` の
  **同期 in-flight ガード**（R-20・§2.3）・状態分岐（initial/loading/success/error）・`describeFailure` の `placement` に応じ
  422 は `ErrorNotice`（`recommendation-input-error-message`）を入力欄近くに・list 非表示、他は全体 `recommendation-error-message`。
  testid `recommendation-initial-display`（初期）。`similarity` は Row に渡さない。
- **依存**: T6（`describeFailure`）・T9・T10・T11（Dumb 群）・T12（フック）。
- **対象シナリオ**（`vi.mock` でフックを置換し状態→表示の繋ぎ込みを検証）:
  - 「自然文の好み入力を送信すると推薦一覧が表示される」`@R-1`（submit→success→list 表示の繋ぎ込み）
  - 「空入力では送信ボタンが無効で無駄なリクエストを送らない」`@R-3`（`canSubmit` 計算→ボタン無効・送信しない）
  - 「422 は入力を直すよう促す日本語を入力欄の近くに出す」`@R-12`（placement=入力欄近く・list 非表示）
  - 「送信中はローディングが表示される」`@R-19`（loading 分岐で LoadingIndicator・list もエラーも出ない）
  - 「送信ボタンを連打してもリクエストは1本だけ」`@R-20`（in-flight 同期ガードで submit が1回）
  - 「初回表示は初期状態と分かる」`@R-23`（`recommendation-initial-display`）
  - 「エラー状態から成功へ遷移すると…」`@R-24`（error→success で error 消え list 出る）
  - 「成功後に 422 経路へ戻ると前回の一覧が残らない」`@R-25`（success→error で list 非表示・入力欄近くに案内）
- **完了条件**: 各 status の表示切替・422 配置・in-flight ガード・初期表示を検証／`only-pages-import-api`（api を import できる唯一の層）を
  `arch:check` で確認／`any` 不使用・typecheck・lint 緑。

### Phase 6 — 結線

#### T14. `App.tsx` を `RecommendationPage` 描画に置換（G-UI-6）
- **内容**: `App.tsx`（現状 `<h1>` のみ）を `RecommendationPage` を描画するだけに置換。`canvas/` は不使用（`.gitkeep` のまま）。
- **依存**: T13。
- **対象シナリオ**: なし（結線。全シナリオの前提となる合成）。
- **完了条件**: `npm run build`（tsc + vite build）緑／`arch:check`・typecheck・lint・`format:check` 緑。

### Phase 7 — styling（Tailwind トークン・testid 非依存）

#### T15. Tailwind トークンで見た目を仕上げる
- **内容**: T2 のトークンで `KindBadge` の種別色（idol/producer・R-10）・`RecommendationRow` の折返し（R-11）・
  レイアウト（primary/surface/text/muted）を整える。**testid・DOM 構造は変えない**（見た目を変えてもテストが壊れない・§11.1）。
  マジック値を散らさずトークン経由（`design` スキル）。
- **依存**: T2・T9・T10・T11・T14。
- **対象シナリオ**（振る舞いは T9/T10 で検証済み。本タスクは視覚仕上げ）:
  - 「アイドルとプロデューサーが視覚的に区別できる」`@R-10`（種別色トークンで区別）
  - 「表示名が長い・特殊文字を含んでもレイアウトが崩れない」`@R-11`（折返しトークン適用）
- **完了条件**: 既存 vitest が全て緑のまま（testid 不変）／`npm run build`・`lint`・`format:check` 緑／
  トークンが `tailwind.config` に集約（マジック色なし）。

### Phase 8 — 目視（DoD の締め）

#### T16. 実 backend への手動接続・目視確認
- **内容**: 別コンポーネント root（`backend/`）で backend を起動（`cd backend && uv run …` uvicorn・0001 のインデックス
  ＝実モデル＋非公開データが必要）。`cd frontend && npm run dev` で Vite を起動し、proxy（T3）経由で
  `POST /api/recommendations` の疎通を目視: 送信→ローディング→一覧（rank 順・種別・similarity 非表示）／
  空入力でボタン無効／エラー経路（422 等）の日本語表示。
- **依存**: T3・T14（＋backend 実起動環境）。
- **対象シナリオ**: なし（`@e2e` の自動化は別タスク。ここは DoD の手動目視）。
- **完了条件**: 実 backend との疎通で主要状態（初期・loading・success・error）が設計どおり観測できる。
  **注**: 実モデル＋非公開データが揃わない環境では目視の一部が実施不可（§3 の論点 G-T16 を参照）。

---

## 2. 推奨実行順序

```
T1・T2・T3（enabling・並行可）
  → T4（machine）→ T5（characterKind）→ T6（errorMessage）      ← lib（内側・純関数 test-first）
  → T7（client）→ T8（recommendations）                          ← api（lib 型を import type）
  → T9（atoms）→ T10（molecules）→ T11（organisms）              ← Dumb（props・testid）
  → T12（useRecommendation）                                     ← 取得フック
  → T13（RecommendationPage）                                    ← Smart
  → T14（App 結線）
  → T15（styling）
  → T16（実 backend 目視）
```

- test-first を厳守（各タスク内で red→green→refactor）。
- 内側（lib/api）→ Dumb → フック → Smart → 結線 → styling → 目視、と依存の下から積む。
- **styling（T15）はロジック・testid が固まった後**に回す（K-UI-6：Tailwind 手戻り回避。ただし折返し等の骨組みは T10 で入れる）。

---

## 3. 網羅確認（acceptance.feature 全27シナリオ → タスク）

`@R-6` と `@R-25` は各2本、計27シナリオ。**全シナリオがいずれかのタスクに紐づく**（primary＝そのシナリオの
振る舞いを最も直接に検証する vitest を持つタスク。supporting＝下層で寄与するタスク）。

| # | シナリオ名 | タグ | primary | supporting |
| --- | --- | --- | --- | --- |
| 1 | 自然文の好み入力を送信すると推薦一覧が表示される | @R-1 | **T13** | T8・T12 |
| 2 | 入力欄は自由記述だと分かるプレースホルダを示す | @R-2 | **T10** | — |
| 3 | 空入力では送信ボタンが無効で無駄なリクエストを送らない | @R-3 | **T13** | T9・T10 |
| 4 | UI は空白・長さ・正規化を判定せず入力をそのまま送信する | @R-4 | **T8** | T13 |
| 5 | 推薦一覧は rank 昇順で1位を最上部に縦に並べる | @R-5 | **T11** | T10 |
| 6 | 各項目に表示名とキャラクター種別が表示される | @R-7 | **T10** | T5・T9 |
| 7 | 僅差の類似度でも数値を出さないので差が誇張されない | @R-6 | **T10** | — |
| 8 | 類似度が負値のキャラクターがいても表示は破綻しない | @R-6 | **T10** | — |
| 9 | 成功時は返った全件を欠落も重複もなく表示する | @R-8 | **T11** | — |
| 10 | 表示順は backend の rank と一致し UI で再ソートしない | @R-9 | **T11** | — |
| 11 | アイドルとプロデューサーが視覚的に区別できる | @R-10 | **T9** | T5・T15 |
| 12 | 表示名が長い・特殊文字を含んでもレイアウトが崩れない | @R-11 | **T10** | T15 |
| 13 | 422 は入力を直すよう促す日本語を入力欄の近くに出す | @R-12 | **T13** | T6 |
| 14 | 503 は一時的に利用できない旨と再試行を促す | @R-13 | **T6** | T13 |
| 15 | 504 は時間内に応答がなかった旨と再試行を促す | @R-14 | **T6** | T13 |
| 16 | 500 は想定外のエラーとして汎用の日本語を出す | @R-15 | **T6** | T13 |
| 17 | 通信断は backend エラーと区別して通信失敗を伝える | @R-16 | **T12** | T7・T8・T6 |
| 18 | 200 でも本文が壊れていれば想定外エラーへ落とす | @R-17 | **T8** | T7・T12・T6 |
| 19 | エラー表示に backend の内部詳細を出さない | @R-18 | **T6** | T7・T10 |
| 20 | 送信中はローディングが表示される | @R-19 | **T13** | T4・T9 |
| 21 | 応答を受け取るとローディングが解消する | @R-21 | **T4** | T12 |
| 22 | 送信ボタンを連打してもリクエストは1本だけ | @R-20 | **T13** | T9・T12 |
| 23 | 応答前に再送すると古い応答が新しい結果を上書きしない | @R-22 | **T4** | T12 |
| 24 | 初回表示は初期状態と分かる | @R-23 | **T13** | T4 |
| 25 | エラー状態から成功へ遷移するとエラーが消え一覧が出る | @R-24 | **T4** | T12・T13 |
| 26 | 成功後に 422 経路へ戻ると前回の一覧が残らない | @R-25 | **T13** | T4 |
| 27 | エラー後に再送すると前回のエラーがクリアされる | @R-25 | **T4** | T12 |

**確認: 全27シナリオが primary タスクを持つ。欠落なし。**（enabling の T1・T2・T3、結線 T14、目視 T16 は
対象シナリオを持たないが、後続の全 vitest／目視の前提として必要。）

---

## 4. トレーサビリティ（R-1〜R-25 → タスク）

design §11 の写像を実装タスクへ落とす。

| 要件 | 主タスク | 補助 |
| --- | --- | --- |
| **R-1** 生値送信・成功で一覧 | T8（生値）・T13（繋ぎ込み） | T12 |
| **R-2** プレースホルダ・選択肢なし | T10 | — |
| **R-3** 空でボタン無効・送信しない | T13（canSubmit） | T9・T10 |
| **R-4** UI で妥当性判定せず生値送信 | T8 | T13 |
| **R-5** rank 昇順で縦並び | T11 | T10 |
| **R-6** similarity 数値を一切出さない | T10（props 型で締め出す） | — |
| **R-7** display_name＋種別表示 | T10 | T5・T9 |
| **R-8** 全件・欠落重複なし | T11 | — |
| **R-9** rank 順保持・再ソートしない | T11 | — |
| **R-10** idol/producer 視覚区別 | T9（ラベル）・T15（色） | T5 |
| **R-11** 長い名前を折返しで全表示 | T10（骨組み）・T15（仕上げ） | — |
| **R-12** 422 入力欄近く・list 非表示 | T13（配置） | T6 |
| **R-13** 503 一時不可の日本語 | T6 | T13 |
| **R-14** 504 タイムアウトの日本語 | T6 | T13 |
| **R-15** 500/その他 汎用日本語 | T6 | T13 |
| **R-16** 通信断→通信失敗（http と区別） | T7・T8・T6 | T12 |
| **R-17** 200 破損→想定外に落とす | T8・T6 | T7・T12 |
| **R-18** 内部詳細（code/英語 msg/stack）を出さない | T6・T7 | T10 |
| **R-19** loading 表示 | T13 | T4・T9 |
| **R-20** in-flight 中は追加送信させない（1本） | T13（同期ガード）・T9（disabled） | T12 |
| **R-21** 応答で loading 解消 | T4 | T12 |
| **R-22** stale 破棄（最新のみ反映） | T4（世代判定） | T12 |
| **R-23** 初期状態表示 | T4（INITIAL_STATE）・T13（表示） | — |
| **R-24** error→success で切替 | T4 | T12・T13 |
| **R-25** 新送信で前回結果/エラー破棄 | T4（SUBMIT 置換） | T13 |

**確認: R-1〜R-25（25件）すべてに主タスクがある。欠番・重複なし。**

---

## 5. 人間ゲート向けの論点・リスク

> **ゲートでの決定はこの節に追記して記録する。**

### 判断を求めたい論点

| # | 論点 | 選択肢 | 推奨 |
| --- | --- | --- | --- |
| **G-T1** | **vitest 設定の置き場**（T1） | (a) `vite.config.ts` に `test` ブロックを併記（単一設定・`/// <reference types="vitest/config" />`） (b) 別 `vitest.config.ts` を新設 | **(a)**。設定を1ファイルに集約し二重管理を避ける。proxy（T3）と同居しても dev/test で干渉しない |
| **G-T2** | **Tailwind トークンの粒度**（T2） | (a) 役割トークン最小（primary/surface/text/muted＋種別色 idol/producer の2色）だけ定義 (b) 余白・タイポ・角丸まで含む広めのトークン | **(a)**。本 feature が要求する視覚差は R-10（種別区別）と R-11（折返し・レイアウト）のみ。`design` スキルのトークン運用に沿いつつ YAGNI。具体の色値（HEX）は実装着手時に `design` スキルを引いて確定（マジック値を散らさない） |
| **G-T3** | **T15 styling をどこまで本 feature に含めるか** | (a) 種別色＋折返し＋最小レイアウトまで（DoD の目視が成立する程度） (b) 余白・タイポの作り込みまで | **(a)**。DoD は「目視確認まで」。作り込みは別 feature に送り、スコープを膨らませない |
| **G-T4** | **フック/ページ vitest を StrictMode 下で回すか**（K-UI-4） | (a) `renderHook`/`render` は素で回す（StrictMode 包まない） (b) `<StrictMode>` で包んで二重実行耐性も検証 | **(a)**。`submit` は effect でなくイベント発火のため二重実行対象外。世代カウンタが競合しても最新のみ反映（K-UI-4）。素で回して意図を明確に |
| **G-T5** | **T16 目視に実モデル＋非公開データを要する点** | (a) backend を実起動できる環境前提で目視（DoD どおり） (b) 実データが無い環境ではエラー経路（422/通信断）と proxy 疎通のみ目視し、成功一覧はスタブ backend で代替（DoD の成功系目視は別途） | **(a) を原則**。実起動できない場合のみ (b) にフォールバックし、成功系の目視は環境が整い次第。**実データ・実モデルは非公開（`.gitignore` 済み）**につき CI では回さない |

### ゲートでの決定（記録）

人間ゲートにて **G-T1〜G-T5 のすべてを推奨どおり (a) で決定**した。

| # | 決定 | 実装への含意 |
| --- | --- | --- |
| **G-T1** | (a) vitest 設定は `vite.config.ts` に `test` ブロックを併記 | 設定を1ファイルに集約（T1）。別 `vitest.config.ts` は作らない |
| **G-T2** | (a) Tailwind トークンは役割最小＋種別色2色 | primary/surface/text/muted＋idol/producer のみ（T2）。具体 HEX は着手時に `design` スキルで確定 |
| **G-T3** | (a) T15 styling は DoD 目視が成立する程度まで | 種別色＋折返し＋最小レイアウト。余白・タイポの作り込みは別 feature |
| **G-T4** | (a) フック/ページ vitest は素で回す（StrictMode で包まない） | submit はイベント発火で二重実行対象外。世代カウンタが最新のみ反映 |
| **G-T5** | (a) T16 目視は backend 実起動環境前提。不可時のみ (b) にフォールバック | 実モデル＋非公開データは非公開につき CI では回さない。成功系目視は環境が整い次第 |

### リスク（design §12 の K-UI と対応）

| # | リスク | 影響 | 緩和（タスク上の措置） |
| --- | --- | --- | --- |
| **K-UI-2** | `similarity` が DTO に存在し、うっかり描画（R-6 違反） | 核心要件の破れ | **T10** で `RecommendationRow` の props に `similarity` を型として持たせない＋「数値が DOM に出ない」を明示 assert |
| **K-UI-6** | Tailwind 未仕上げのまま styling 着手で手戻り | styling 手戻り | **T15 を最後**に置き、ロジック・testid（T4〜T14）を先に固める。折返し骨組みのみ T10 に前倒し |
| **K-UI-1** | R-20（in-flight 遮断）と R-22（stale 許容）が一見矛盾 | 実装方針がぶれる | 層で分離: **R-20＝T13 のボタン無効＋同期ガード（UI 関門）**、**R-22＝T4 の世代カウンタ（下層の網・リデューサ単体テスト）** |
| **K-UI-3** | backend ポート/proxy のずれ | dev で全リクエスト失敗（通信断表示） | **T3** で proxy target を1箇所に集約・**T16** で疎通を目視。将来ポート可変なら proxy target を env 化（design G-UI-5(b)） |
| **K-UI-5** | `isRecommendationResponse` の甘い絞り込み | 破損レスポンスを success 扱い | **T8** で items が配列・各要素5項目・`character_kind` が `idol/producer` を検査、破損ケースを固定テスト |
| **G-T-verbatim** | `verbatimModuleSyntax: true` 下で api→lib を値 import すると depcruise/型で失敗 | ビルド/arch エラー | **T8** で `Failure` 等の型は必ず `import type`（型のみ import は depcruise 対象外＝実行時依存を作らない） |

### specify への差し戻しが必要な点

**現時点では無し。** design.md が R-1〜R-25 を全設計要素へ写像済みで、本 tasks は既存27シナリオを参照・グルーピングするのみ
（新規 Gherkin・要件を作らない）。backend 契約（0001 §5）は不変更。
