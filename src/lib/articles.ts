// ビルド時にmicroCMSから記事一覧を1回だけ取得し、
// ページ作成と /site-status.json の両方で同じデータを使う。
export interface Article {
  id: string;
  title: string;
  revisedAt: string;
}

const domain = process.env.MICROCMS_SERVICE_DOMAIN;
const apiKey = process.env.MICROCMS_API_KEY;

async function fetchArticles(): Promise<Article[]> {
  if (!domain || !apiKey) {
    // ローカル確認用モック。環境変数がないときだけ使う。
    return [
      { id: 'mock-1', title: 'モック記事1', revisedAt: '2026-12-23T00:00:00.000Z' },
      { id: 'mock-2', title: 'モック記事2', revisedAt: '2026-12-23T01:00:00.000Z' },
    ];
  }
  const res = await fetch(
    `https://${domain}.microcms.io/api/v1/articles?limit=100&fields=id,title,revisedAt`,
    { headers: { 'X-MICROCMS-API-KEY': apiKey } },
  );
  if (!res.ok) {
    throw new Error(`microCMS API error: ${res.status}`);
  }
  const data = await res.json();
  return data.contents as Article[];
}

let cache: Promise<Article[]> | undefined;
export function getArticles(): Promise<Article[]> {
  cache ??= fetchArticles();
  return cache;
}
