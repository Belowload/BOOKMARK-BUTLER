import os
from datetime import date, datetime, time, timedelta, timezone

import httpx
import recurring_ical_events
from icalendar import Calendar
from dotenv import load_dotenv


TAIPEI_TZ = timezone(timedelta(hours=8), "Asia/Taipei")
CONTEXT_KEYWORDS = (
    "三餐",
    "早餐",
    "午餐",
    "晚餐",
    "睡前閱讀",
    "閱讀",
    "小憩",
    "休息",
    "通勤",
    "用餐",
)

load_dotenv()


def _as_taipei_datetime(value) -> datetime:
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=TAIPEI_TZ)
        return value.astimezone(TAIPEI_TZ)

    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=TAIPEI_TZ)

    raise ValueError("行事曆事件缺少有效的開始或結束時間")


def get_current_free_minutes() -> dict:
    """Fetch today's calendar events and calculate time from real ICS occurrences."""
    now = datetime.now(TAIPEI_TZ)
    ics_url = os.getenv("CALENDAR_ICS_URL", "").strip()
    if not ics_url:
        print(f"行事曆比較時間（台灣 UTC+8）：{now.isoformat()}", flush=True)
        print("今日真實行程清單：無法讀取（未設定 CALENDAR_ICS_URL）", flush=True)
        return {
            "free_minutes": None,
            "next_event_title": None,
            "next_event_time": None,
            "current_event_title": None,
            "is_current_event": False,
            "error": "尚未設定 CALENDAR_ICS_URL，請在 .env 填入私人行事曆 ICS 網址。",
            "no_events_today": False,
        }

    configured_url = ics_url
    if configured_url.lower().startswith("webcal://"):
        ics_url = "https://" + configured_url[len("webcal://"):]

    try:
        response = httpx.get(ics_url, timeout=15.0, follow_redirects=True)
        response.raise_for_status()
        calendar = Calendar.from_ical(response.content)

        day_start = datetime.combine(now.date(), time.min, tzinfo=TAIPEI_TZ)
        day_end = day_start + timedelta(days=1)
        events = recurring_ical_events.of(calendar).between(day_start, day_end)

        occurrences = []
        for event in events:
            start_value = event.get("DTSTART")
            end_value = event.get("DTEND")
            if start_value is None or end_value is None:
                continue

            starts_at = _as_taipei_datetime(start_value.dt)
            ends_at = _as_taipei_datetime(end_value.dt)
            if ends_at <= starts_at:
                continue

            summary = event.get("SUMMARY")
            title = str(summary) if summary is not None else ""
            occurrences.append((starts_at, ends_at, title))

        occurrences.sort(key=lambda occurrence: occurrence[0])
        print(f"行事曆比較時間（台灣 UTC+8）：{now.isoformat()}", flush=True)
        if occurrences:
            print("抓到的今日真實行程清單（標題與起訖時間）：", flush=True)
            for starts_at, ends_at, title in occurrences:
                print(f"- {title or '（ICS 未提供標題）'} | {starts_at.isoformat()} 至 {ends_at.isoformat()}", flush=True)
        else:
            print("抓到的今日真實行程清單：目前無行程", flush=True)

        current_event = next((event for event in occurrences if event[0] <= now < event[1]), None)
        next_event = next((event for event in occurrences if event[0] > now), None)

        if current_event:
            _, ends_at, current_title = current_event
            is_context_event = any(keyword in current_title for keyword in CONTEXT_KEYWORDS)
            free_minutes = max(0, int((ends_at - now).total_seconds() // 60)) if is_context_event else 0
            return {
                "free_minutes": free_minutes,
                "next_event_title": next_event[2] if next_event else None,
                "next_event_time": next_event[0].isoformat() if next_event else None,
                "current_event_title": current_title,
                "is_current_event": True,
                "error": None,
                "no_events_today": False,
            }

        if next_event:
            starts_at, _, title = next_event
            free_minutes = max(0, int((starts_at - now).total_seconds() // 60))
            return {
                "free_minutes": free_minutes,
                "next_event_title": title,
                "next_event_time": starts_at.isoformat(),
                "current_event_title": None,
                "is_current_event": False,
                "error": None,
                "no_events_today": False,
            }

        no_events_message = "目前無行程" if not occurrences else "目前無後續行程"
        return {
            "free_minutes": None,
            "next_event_title": None,
            "next_event_time": None,
            "current_event_title": None,
            "is_current_event": False,
            "error": no_events_message,
            "no_events_today": not occurrences,
        }
    except Exception as exc:
        error_message = str(exc).strip() or type(exc).__name__
        error_message = error_message.replace(configured_url, "[CALENDAR_ICS_URL]").replace(ics_url, "[CALENDAR_ICS_URL]")
        print(f"行事曆比較時間（台灣 UTC+8）：{now.isoformat()}", flush=True)
        print(f"抓取或解析今日真實行程失敗：{type(exc).__name__}: {error_message}", flush=True)
        return {
            "free_minutes": None,
            "next_event_title": None,
            "next_event_time": None,
            "current_event_title": None,
            "is_current_event": False,
            "error": f"讀取行事曆失敗（{type(exc).__name__}）：{error_message}",
            "no_events_today": False,
        }
