# ssg-grafana-verification

SSGサイトの更新が止まったことにGrafanaで気づけるかを検証するためのサイトです。

## 仕組み

- microCMSで記事を公開・更新すると、WebhookがGitHub Actionsのワークフローを起動します（`repository_dispatch`、type: `microcms-update`）。
- ワークフローがAstroでサイトをビルドし、Cloudflare Workersへデプロイします。
- ビルド時にmicroCMSの記事一覧（`id`、`title`、`revisedAt`）を1回だけ取得し、記事ページと `/site-status.json` の両方に同じデータを使います。
- `/site-status.json` には `Cache-Control: no-store` を付け、CDNにキャッシュさせません。

## 作り方

1. microCMSに `articles` API（`title` テキスト）を作り、記事を数件公開する。
2. このリポジトリのSecretsに次を登録する。
   - `MICROCMS_SERVICE_DOMAIN`: microCMSのサービスID
   - `MICROCMS_API_KEY`: 公開中のコンテンツを取得する権限だけのAPIキー
   - `CLOUDFLARE_API_TOKEN`: Workersへのデプロイ権限のあるトークン
   - `CLOUDFLARE_ACCOUNT_ID`: CloudflareのアカウントID
3. microCMSのWebhook設定でGitHub Actions連携を選び、このリポジトリとワークフロー（deploy.yml）、GitHubのトークンを設定する。
4. 記事を更新すると、自動で再ビルド・再デプロイされる。

## ローカルでビルドする

環境変数がない場合はモック記事でビルドできます。

```bash
npm ci
npm run build
```

実データでビルドする場合は `MICROCMS_SERVICE_DOMAIN` と `MICROCMS_API_KEY` を設定してください。
