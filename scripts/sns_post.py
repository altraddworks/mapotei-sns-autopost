#!/usr/bin/env python3
"""Sanity の「おしらせ」「ブログ」「出店情報」を Instagram / Facebook ページに投稿する。

使い方:
  python3 scripts/sns_post.py prepare <SanityのドキュメントID>   # 文案と画像を作って payload.json に保存
  python3 scripts/sns_post.py post                              # payload.json を投稿(要 META_PAGE_TOKEN)

外部ライブラリは使わず、Python 標準ライブラリだけで動く。
"""
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

SANITY_PROJECT_ID = os.environ.get("SANITY_PROJECT_ID", "g22ztg19")
SANITY_DATASET = os.environ.get("SANITY_DATASET", "production")
SITE_URL = os.environ.get("SITE_URL", "https://mapotei.com")
GRAPH_VERSION = os.environ.get("GRAPH_API_VERSION", "v27.0")
FB_PAGE_ID = os.environ.get("FB_PAGE_ID", "")
IG_USER_ID = os.environ.get("IG_USER_ID", "")
PAYLOAD_PATH = os.environ.get("PAYLOAD_PATH", "payload.json")
JST = timezone(timedelta(hours=9))
IG_CAPTION_MAX = 2200

QUERY = """*[_id == $id && _type in ["news", "blog", "shutten"]][0]{
  _id, _type, title, excerpt, category, wpId, publishedAt,
  "text": pt::text(body),
  "imageUrl": thumbnail.asset->url
}"""


def http_json(url, data=None, method=None):
    body = None
    headers = {"User-Agent": "mapotei-sns-autopost"}
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.loads(res.read().decode())
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")
        raise RuntimeError(f"HTTP {e.code} {url.split('?')[0]}: {detail}") from None


def fetch_news(doc_id):
    params = urllib.parse.urlencode({"query": QUERY, "$id": json.dumps(doc_id)})
    # CDN を通さない api.sanity.io を使い、公開直後でも最新を読む
    url = f"https://{SANITY_PROJECT_ID}.api.sanity.io/v2023-01-01/data/query/{SANITY_DATASET}?{params}"
    return http_json(url).get("result")


# Sanityの種類 → WebのURLの区切り(おしらせ / ブログ / 出店情報)
URL_SECTION = {"news": "news", "blog": "blog", "shutten": "event"}


def article_url(doc):
    published = datetime.fromisoformat(doc["publishedAt"].replace("Z", "+00:00")).astimezone(JST)
    return f"{SITE_URL}/{URL_SECTION[doc['_type']]}/{published:%Y/%m/%d}/{doc['wpId']}/"


def instagram_image_url(image):
    """Sanity の画像変換で、Instagram が受け付ける形(JPEG・縦横比 4:5〜1.91:1・幅1440以下)にする。"""
    if not image:
        return None
    m = re.search(r"-(\d+)x(\d+)\.\w+$", image)
    params = "fm=jpg&q=90"
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        ratio = w / h
        if ratio < 0.8:  # 縦長すぎ → 4:5 に中央で切り抜く
            params += "&w=1080&h=1350&fit=crop"
        elif ratio > 1.91:  # 横長すぎ → 1.91:1 に切り抜く
            params += "&w=1440&h=754&fit=crop"
        elif w > 1440:
            params += "&w=1440"
    return f"{image}?{params}"


def build_payload(doc):
    title = (doc.get("title") or "").strip()
    text = (doc.get("text") or "").strip() or (doc.get("excerpt") or "").strip()
    url = article_url(doc)
    ig_caption = f"{title}\n\n{text}".strip()
    if len(ig_caption) > IG_CAPTION_MAX:
        ig_caption = ig_caption[: IG_CAPTION_MAX - 1] + "…"
    fb_message = f"{title}\n\n{text}\n\n{url}".strip()
    image_jpg = instagram_image_url(doc.get("imageUrl"))
    return {
        "doc_id": doc["_id"],
        "title": title,
        "article_url": url,
        "image_url": image_jpg,
        "ig_caption": ig_caption,
        "fb_message": fb_message,
    }


def write_summary(p):
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    lines = [
        f"## 投稿内容の確認: {p['title']}",
        "",
        f"Web記事: {p['article_url']}",
        "",
        f"![画像]({p['image_url']})" if p["image_url"] else "**画像がありません(サムネイル未設定)**",
        "",
        "### Instagram",
        "```",
        p["ig_caption"],
        "```",
        "### Facebook",
        "```",
        p["fb_message"],
        "```",
        "",
        "問題なければ、このページ上部の「Review deployments」から承認すると投稿されます。",
    ]
    text = "\n".join(lines)
    print(text)
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n")


def cmd_prepare(doc_id):
    doc_id = doc_id.strip()
    if doc_id.startswith("drafts."):
        sys.exit("下書き(drafts.)は対象外です。公開済みの記事だけ投稿します。")
    doc = fetch_news(doc_id)
    if not doc:
        sys.exit(f"記事が見つかりません(おしらせ・ブログ・出店情報のみ対象): {doc_id}")
    payload = build_payload(doc)
    if not payload["image_url"]:
        sys.exit("サムネイル画像がないため、Instagramに投稿できません。Sanityでサムネイルを設定してください。")
    with open(PAYLOAD_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    write_summary(payload)


def graph(path, data):
    return http_json(f"https://graph.facebook.com/{GRAPH_VERSION}/{path}", data=data, method="POST")


def graph_get(path, params):
    q = urllib.parse.urlencode(params)
    return http_json(f"https://graph.facebook.com/{GRAPH_VERSION}/{path}?{q}")


def post_instagram(p, token):
    container = graph(f"{IG_USER_ID}/media", {
        "image_url": p["image_url"],
        "caption": p["ig_caption"],
        "access_token": token,
    })["id"]
    for _ in range(30):
        status = graph_get(container, {"fields": "status_code", "access_token": token}).get("status_code")
        if status == "FINISHED":
            break
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagramの画像処理に失敗しました: {status}")
        time.sleep(4)
    else:
        raise RuntimeError("Instagramの画像処理が時間内に終わりませんでした")
    media = graph(f"{IG_USER_ID}/media_publish", {"creation_id": container, "access_token": token})
    return media["id"]


def post_facebook(p, token):
    res = graph(f"{FB_PAGE_ID}/photos", {
        "url": p["image_url"],
        "message": p["fb_message"],
        "published": "true",
        "access_token": token,
    })
    return res.get("post_id") or res.get("id")


def cmd_post():
    token = os.environ.get("META_PAGE_TOKEN")
    if not token:
        sys.exit("META_PAGE_TOKEN が設定されていません")
    if not (FB_PAGE_ID and IG_USER_ID):
        sys.exit("FB_PAGE_ID / IG_USER_ID が設定されていません")
    with open(PAYLOAD_PATH, encoding="utf-8") as f:
        p = json.load(f)
    # システムユーザーのトークンが渡された場合は、ページ用のトークンに取り替える
    try:
        page_token = graph_get(FB_PAGE_ID, {"fields": "access_token", "access_token": token}).get("access_token")
        if page_token:
            token = page_token
    except Exception as e:
        print(f"ページ用トークンの取得をスキップ: {e}")
    errors = []
    for name, fn in (("Instagram", post_instagram), ("Facebook", post_facebook)):
        try:
            print(f"{name}: 投稿しました (id {fn(p, token)})")
        except Exception as e:  # 片方が失敗してももう片方は投稿する
            print(f"{name}: 失敗しました: {e}")
            errors.append(name)
    if errors:
        sys.exit("投稿に失敗: " + ", ".join(errors))


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "prepare":
        cmd_prepare(sys.argv[2])
    elif len(sys.argv) == 2 and sys.argv[1] == "post":
        cmd_post()
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
