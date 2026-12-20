import json
import os

from dotenv import load_dotenv
from google import genai


load_dotenv()

CATEGORIES = ["休閒", "健康", "財經", "科技", "學習", "其他"]


def analyze_content(title: str, content: str) -> dict:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("未設定 GEMINI_API_KEY")

    client = genai.Client(api_key=api_key)
    prompt = f"""
請分析以下收藏內容，並嚴格只回傳一個 JSON物件，不要使用 Markdown code block。
必須包含以下四個欄位：
- summary：字串，條列式呈現 3 行重點；請使用換行字元分隔三行
- tags：字串，包含 2 到 5 個逗號分隔的繁體中文或英文標籤，不要包含井號
- estimated_minutes：整數，預估閱讀或觀看分鐘數
- category：字串，必須且只能從此清單擇一：{", ".join(CATEGORIES)}

標題：{title}
內文：
{content[:4000]}
"""

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config={"response_mime_type": "application/json"},
    )

    try:
        result = json.loads(response.text)
    except json.JSONDecodeError:
        return {
            "summary": "無法取得AI摘要。",
            "tags": "未分類",
            "estimated_minutes": 0,
            "category": "其他",
        }

    category = result.get("category")
    if category not in CATEGORIES:
        category = "其他"

    return {
        "summary": str(result.get("summary", "無法取得AI摘要。")),
        "tags": str(result.get("tags", "未分類")),
        "estimated_minutes": int(result.get("estimated_minutes", 0)),
        "category": category,
    }


def pick_bookmark_by_context(bookmarks, available_minutes, current_event_title, next_event_title):
    eligible = []
    for bookmark in bookmarks:
        bookmark_data = {
            "id": bookmark.id,
            "title": bookmark.title,
            "summary": bookmark.summary,
            "tags": bookmark.tags,
            "estimated_minutes": bookmark.estimated_minutes,
            "category": bookmark.category,
        }
        if bookmark_data["estimated_minutes"] is not None and bookmark_data["estimated_minutes"] <= available_minutes:
            eligible.append(bookmark_data)

    if not eligible:
        return {
            "recommended_ids": [],
            "reason": f"目前情境為「{current_event_title or next_event_title or '一般空檔'}」，但沒有符合 {available_minutes} 分鐘空檔的未讀收藏。",
        }

    context = current_event_title or next_event_title or "沒有特定行程情境"
    fallback = sorted(
        eligible,
        key=lambda item: (-(item["estimated_minutes"] or 0), -item["id"]),
    )[:2]
    fallback_ids = [item["id"] for item in fallback]

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return {
            "recommended_ids": fallback_ids,
            "reason": f"目前情境為「{context}」，先依 {available_minutes} 分鐘空檔挑選最契合的收藏。",
        }

    prompt = f"""
你是情境感知的閱讀與影音收藏推薦 Agent。請依照目前行程情境，從候選清單中挑選 1 到 2 筆適合的收藏。
目前正在進行的行程：{current_event_title or "無"}
下一個行程：{next_event_title or "無"}
可用時間：{available_minutes} 分鐘

挑選偏好：
- 「三餐 / 早餐 / 午餐 / 晚餐 / 小憩 / 休息 / 通勤」：偏好輕鬆、生活化、娛樂或短篇新聞內容。
- 「睡前閱讀」：偏好深度散文、心靈、故事或低刺激性的知識長文，避免太硬核的技術除錯文。
- 「睡前閱讀 / 休閒閱讀」優先考慮「休閒」分類；「通勤 / 早安」可搭配「財經 / 科技 / 學習」分類。
- 若沒有特定情境，挑選與可用時間最契合或較新的內容。
- 只能選擇候選清單中的 id，且預估時間必須不超過可用時間；最多推薦 2 筆。

候選收藏 JSON：
{json.dumps(eligible, ensure_ascii=False)}

請嚴格只回傳 JSON，不要使用 Markdown 或其他文字，格式為：
{{"recommended_ids": [整數id], "reason": "結合當下行程情境與時間的一句自然推薦理由"}}
"""

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config={"response_mime_type": "application/json"},
        )
        result = json.loads(response.text)
        eligible_ids = {item["id"] for item in eligible}
        recommended_ids = []
        for candidate_id in result.get("recommended_ids", []):
            if isinstance(candidate_id, int) and candidate_id in eligible_ids and candidate_id not in recommended_ids:
                recommended_ids.append(candidate_id)
            if len(recommended_ids) == 2:
                break

        if not recommended_ids:
            recommended_ids = fallback_ids
        reason = result.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            reason = f"「{context}」情境下，為你挑選了符合 {available_minutes} 分鐘空檔的內容。"
        return {"recommended_ids": recommended_ids, "reason": reason.strip()}
    except Exception:
        return {
            "recommended_ids": fallback_ids,
            "reason": f"AI 暫時無法連線；依「{context}」情境與 {available_minutes} 分鐘空檔，先為你挑選最契合的收藏。",
        }
