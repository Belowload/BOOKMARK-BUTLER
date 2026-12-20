import sqlite3
from typing import Literal
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from agent import analyze_content, pick_bookmark_by_context
from calendar_service import TAIPEI_TZ, get_current_free_minutes
from database import Bookmark, get_db
from extractor import extract_content


app = FastAPI(title="跨平台收藏夾管家 API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class CollectRequest(BaseModel):
    url: str
    title: str = ""


class BookmarkResponse(BaseModel):
    id: int
    url: str
    title: str
    summary: str | None
    tags: str | None
    estimated_minutes: int | None
    category: str
    status: Literal["unread", "archived"]
    created_at: str

    model_config = {"from_attributes": True}


@app.post("/collect", response_model=BookmarkResponse)
def collect(request: CollectRequest, db: Session = Depends(get_db)):
    existing = db.scalar(select(Bookmark).where(Bookmark.url == request.url))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="此網址已收藏",
        )

    extracted = extract_content(request.url)
    title = request.title.strip() or extracted.get("title", "") or "未命名收藏"
    content = extracted.get("content", "")

    ai_result = analyze_content(title, content)

    bookmark = Bookmark(
        url=request.url,
        title=title,
        summary=ai_result["summary"],
        tags=ai_result["tags"],
        estimated_minutes=ai_result["estimated_minutes"],
        category=ai_result.get("category", "其他"),
        status="unread",
    )
    db.add(bookmark)
    db.commit()
    db.refresh(bookmark)

    return {
        "id": bookmark.id,
        "url": bookmark.url,
        "title": bookmark.title,
        "summary": bookmark.summary,
        "tags": bookmark.tags,
        "estimated_minutes": bookmark.estimated_minutes,
        "category": bookmark.category,
        "status": bookmark.status,
        "created_at": bookmark.created_at.isoformat(),
    }


@app.get("/bookmarks", response_model=list[BookmarkResponse])
def list_unread_bookmarks(category: str | None = None, db: Session = Depends(get_db)):
    query = select(Bookmark).where(Bookmark.status == "unread")
    if category and category != "全部":
        query = query.where(Bookmark.category == category)
    bookmarks = db.scalars(query.order_by(Bookmark.created_at.desc())).all()

    return [
        {
            "id": bookmark.id,
            "url": bookmark.url,
            "title": bookmark.title,
            "summary": bookmark.summary,
            "tags": bookmark.tags,
            "estimated_minutes": bookmark.estimated_minutes,
            "category": bookmark.category,
            "status": bookmark.status,
            "created_at": bookmark.created_at.isoformat(),
        }
        for bookmark in bookmarks
    ]


@app.patch("/bookmarks/{bookmark_id}/archive", response_model=BookmarkResponse)
def archive_bookmark(bookmark_id: int, db: Session = Depends(get_db)):
    bookmark = db.get(Bookmark, bookmark_id)
    if bookmark is None:
        raise HTTPException(status_code=404, detail="找不到此收藏")

    bookmark.status = "archived"
    db.commit()
    db.refresh(bookmark)

    return {
        "id": bookmark.id,
        "url": bookmark.url,
        "title": bookmark.title,
        "summary": bookmark.summary,
        "tags": bookmark.tags,
        "estimated_minutes": bookmark.estimated_minutes,
        "category": bookmark.category,
        "status": bookmark.status,
        "created_at": bookmark.created_at.isoformat(),
    }


@app.get("/recommend")
def recommend_bookmarks(available_minutes: int = 15, db: Session = Depends(get_db)):
    if available_minutes <= 0:
        raise HTTPException(status_code=422, detail="available_minutes 必須是正整數")

    candidates = db.scalars(
        select(Bookmark)
        .where(
            Bookmark.status == "unread",
            Bookmark.estimated_minutes.is_not(None),
            Bookmark.estimated_minutes <= available_minutes,
        )
        .order_by(Bookmark.created_at.desc())
    ).all()

    if not candidates:
        return {
            "recommended": [],
            "reason": "目前沒有適合這個時間長度的未讀收藏，可以放鬆休息一下！",
        }

    ranked = sorted(
        candidates,
        key=lambda bookmark: (
            -(bookmark.estimated_minutes or 0),
            -(bookmark.created_at.timestamp() if bookmark.created_at else 0),
        ),
    )
    recommended = ranked[:2]

    recommended_data = [
        {
            "id": bookmark.id,
            "url": bookmark.url,
            "title": bookmark.title,
            "summary": bookmark.summary,
            "tags": bookmark.tags,
            "estimated_minutes": bookmark.estimated_minutes,
            "category": bookmark.category,
            "status": bookmark.status,
            "created_at": bookmark.created_at.isoformat(),
        }
        for bookmark in recommended
    ]

    best_minutes = recommended[0].estimated_minutes or 0
    return {
        "recommended": recommended_data,
        "reason": f"偵測到你有 {available_minutes} 分鐘空檔，優先挑選預估只需 {best_minutes} 分鐘的內容；這個長度剛好適合現在消化，也排除了較長的收藏！",
    }


@app.get("/recommend/calendar")
def recommend_from_calendar(db: Session = Depends(get_db)):
    calendar_info = get_current_free_minutes()
    free_minutes = calendar_info.get("free_minutes")

    if free_minutes is None:
        return {
            "calendar_info": calendar_info,
            "recommended": [],
            "reason": calendar_info.get("error") or "目前無法取得行事曆空檔。",
        }

    candidates = db.scalars(
        select(Bookmark)
        .where(
            Bookmark.status == "unread",
            Bookmark.estimated_minutes.is_not(None),
            Bookmark.estimated_minutes <= free_minutes,
        )
        .order_by(Bookmark.created_at.desc())
    ).all()
    pick = pick_bookmark_by_context(
        candidates,
        free_minutes,
        calendar_info.get("current_event_title"),
        calendar_info.get("next_event_title"),
    )
    bookmarks_by_id = {bookmark.id: bookmark for bookmark in candidates}
    recommended = [
        {
            "id": bookmark.id,
            "url": bookmark.url,
            "title": bookmark.title,
            "summary": bookmark.summary,
            "tags": bookmark.tags,
            "estimated_minutes": bookmark.estimated_minutes,
            "category": bookmark.category,
            "status": bookmark.status,
            "created_at": bookmark.created_at.isoformat(),
        }
        for bookmark_id in pick["recommended_ids"]
        if (bookmark := bookmarks_by_id.get(bookmark_id)) is not None
    ]

    return {
        "calendar_info": calendar_info,
        "recommended": recommended,
        "reason": pick["reason"],
    }

from fastapi import HTTPException
from pydantic import BaseModel

class StatusUpdate(BaseModel):
    status: str  # "unread" 或 "archived"

# 1. 更新書籤狀態（封存 / 取消封存）
@app.patch("/bookmarks/{bookmark_id}/status")
def update_bookmark_status(bookmark_id: int, payload: StatusUpdate):
    if payload.status not in ("unread", "archived", "read"):
        raise HTTPException(status_code=400, detail="無效的狀態")
    
    conn = sqlite3.connect("scavenger.db") # 請換成你實際的 DB 檔名
    cursor = conn.cursor()
    cursor.execute(
        "UPDATE bookmarks SET status = ? WHERE id = ?",
        (payload.status, bookmark_id)
    )
    conn.commit()
    conn.close()
    return {"message": "狀態已更新", "id": bookmark_id, "status": payload.status}

@app.get("/bookmarks")
def get_bookmarks(status: str = "unread"):
    conn = sqlite3.connect("scavenger.db")
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM bookmarks WHERE status = ? ORDER BY created_at DESC", (status,))
    rows = [dict(row) for row in cursor.fetchall()]
    conn.close()
    return rows

from fastapi.responses import FileResponse

@app.get("/")
def read_index():
    return FileResponse("index.html")