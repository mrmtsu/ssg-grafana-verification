import { getArticles } from '../lib/articles';

// ページ作成に使ったのと同じ取得結果を書き出す。再取得はしない。
export async function GET() {
  const articles = await getArticles();
  return new Response(
    JSON.stringify({ builtAt: new Date().toISOString(), articles }),
    { headers: { 'Content-Type': 'application/json' } },
  );
}
