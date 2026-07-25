/** ローディング表示（Dumb・atom）。送信中の状態を観測可能にする（R-19）。 */
export function LoadingIndicator() {
  return (
    <p
      data-testid="recommendation-loading-display"
      className="animate-pulse py-2 text-muted"
      role="status"
    >
      読み込み中…
    </p>
  );
}
