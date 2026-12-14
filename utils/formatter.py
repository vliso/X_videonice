"""将统一解析结果转换为 Telegram 纯文本。"""


def format_media_message(content: dict) -> str:
    media = content.get("media") or []
    tweet = content.get("tweet") or {}
    if not media and not tweet.get("raw_text"):
        return "❌ 未找到可解析的正文或媒体"

    lines = []
    author = tweet.get("author_name")
    handle = tweet.get("author_handle")
    if author:
        lines.append(f"👤 {author}" + (f" (@{handle})" if handle else ""))
    elif handle:
        lines.append(f"👤 @{handle}")
    if tweet.get("raw_text"):
        if lines:
            lines.append("")
        lines.append(tweet["raw_text"].strip()[:600])

    if media:
        if lines:
            lines.append("")
        lines.append(f"📦 共解析到 {len(media)} 项媒体：")
        kind_labels = {"video": "🎬 视频", "gif": "🎞️ 实况动图", "photo": "🖼️ 原图"}
        for item in media:
            label = kind_labels.get(item.get("kind"), "📎 媒体")
            size_info = f" ({item['width']}x{item['height']})" if item.get("width") and item.get("height") else ""
            lines.append(f"{item['index'] + 1}. {label}{size_info}\n{item.get('url', '')}")

    return "\n".join(lines)[:4000]
