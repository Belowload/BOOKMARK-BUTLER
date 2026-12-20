from urllib.parse import parse_qs, urlparse

import httpx
from bs4 import BeautifulSoup

from youtube_transcript_api import YouTubeTranscriptApi


YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def _extract_youtube_id(url: str) -> str | None:
    parsed = urlparse(url)
    host = parsed.hostname or ""

    if host.lower() == "youtu.be":
        return parsed.path.strip("/").split("/")[0] or None

    if host.lower() in YOUTUBE_HOSTS:
        if parsed.path == "/watch":
            return parse_qs(parsed.query).get("v", [None])[0]
        if parsed.path.startswith("/shorts/"):
            return parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else None
        if parsed.path.startswith("/embed/"):
            return parsed.path.split("/")[2] if len(parsed.path.split("/")) > 2 else None

    return None


def _youtube_title(url: str) -> str:
    try:
        response = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": url, "format": "json"},
            timeout=10.0,
            follow_redirects=True,
        )
        response.raise_for_status()
        title = response.json().get("title")
        if isinstance(title, str) and title.strip():
            return title.strip()
    except Exception:
        pass
    return "YouTube影片"


def extract_youtube_transcript(video_id: str) -> str:
    try:
        api = YouTubeTranscriptApi()
        transcript = api.fetch(video_id, languages=("zh-TW", "zh-Hant", "zh", "en"))
        text_parts = []
        for snippet in transcript:
            text = getattr(snippet, "text", None)
            if text:
                text_parts.append(text)
        if text_parts:
            return " ".join(text_parts)[:4000]
    except Exception:
        pass

    try:
        transcript = YouTubeTranscriptApi.get_transcript(
            video_id,
            languages=["zh-TW", "zh-Hant", "zh", "en"],
        )
        text_parts = [item.get("text", "") for item in transcript if item.get("text")]
        if text_parts:
            return " ".join(text_parts)[:4000]
    except Exception:
        pass

    return "無法取得YouTube字幕；可能是影片未提供字幕、字幕被停用或受區域限制。"


def extract_content(url: str) -> dict[str, str]:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()

    video_id = _extract_youtube_id(url) if host in YOUTUBE_HOSTS or host == "youtu.be" else None
    if video_id:
        return {
            "title": _youtube_title(url),
            "content": extract_youtube_transcript(video_id),
        }

    try:
        response = httpx.get(
            url,
            timeout=15.0,
            follow_redirects=True,
            headers={"User-Agent": "Bookmark-Scavenger/1.0"},
        )
        response.raise_for_status()
    except Exception as exc:
        return {"title": "", "content": f"無法取得網頁內容：{exc}"}

    soup = BeautifulSoup(response.text, "html.parser")

    for element in soup(["script", "style", "nav", "footer", "header", "aside"]):
        element.decompose()

    page_title = ""
    if soup.title and soup.title.get_text(strip=True):
        page_title = soup.title.get_text(" ", strip=True)

    candidates = soup.select("article, main")
    if candidates:
        text = " ".join(part.get_text(" ", strip=True) for part in candidates)
    else:
        text = soup.get_text(" ", strip=True)

    text = " ".join(text.split())
    return {"title": page_title, "content": text[:4000]}
