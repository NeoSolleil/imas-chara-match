import { RecommendationPage } from "./components/pages/RecommendationPage";

/** アプリのルート。推薦画面（唯一の Smart）を surface 背景の全画面コンテナに載せる（G-UI-6）。 */
export function App() {
  return (
    <div className="min-h-screen bg-surface text-text">
      <RecommendationPage />
    </div>
  );
}
