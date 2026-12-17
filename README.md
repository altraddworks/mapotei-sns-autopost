# マーポー亭 おしらせ → SNS 自動投稿

Sanity で「おしらせ」を公開すると、承認後に Instagram(mapotei_izumi)と Facebook ページ(泉食堂マーポー亭)へ自動で投稿する仕組みです。

## 流れ

1. Sanity Studio でおしらせを公開する
2. Sanity の Webhook が GitHub に合図を送る(数秒)
3. GitHub Actions が記事を読み、投稿文と画像を用意する
4. 承認者にメール・GitHubアプリで「承認待ち」の通知が届く
5. 実行ページで内容を確認し「Review deployments」→「Approve and deploy」を押す
6. Instagram と Facebook に投稿される(1分ほど)

承認しなければ投稿されません。不要なときは「Reject」を押します。

## 投稿内容

- 画像: おしらせの「サムネイル」(kv画像)を JPEG に変換して使用
- Instagram: タイトル + 本文
- Facebook: タイトル + 本文 + Web記事のURL
- X は対象外(手動)

## 設定

| 場所 | 名前 | 内容 |
| --- | --- | --- |
| Settings → Secrets and variables → Actions | `META_PAGE_TOKEN` | Facebookページのアクセストークン(期限なし) |
| Settings → Environments | `sns-approval` | Required reviewers に承認者を設定 |
| Sanity manage → API → Webhooks | (1つ) | 下記 |

### Sanity Webhook

- URL: `https://api.github.com/repos/<owner>/<repo>/dispatches`
- Dataset: `production`
- Trigger on: **Create** のみ
- Filter: `_type in ["news", "blog", "shutten"]`(おしらせだけにするなら `_type == "news"`)
- Projection:
  ```
  {"event_type": "sanity-news-published", "client_payload": {"doc_id": _id}}
  ```
- HTTP method: POST
- HTTP Headers:
  - `Authorization`: `Bearer <GitHubのfine-grainedトークン(このリポジトリの Contents: Read and write)>`
  - `Accept`: `application/vnd.github+json`
- Drafts / Versions: 含めない

## 手動で動かす

Actions → 「おしらせをSNSに投稿」→ Run workflow。SanityのドキュメントIDを入れ、「確認だけ」にチェックを入れると投稿せずに文案と画像だけ確認できます。
