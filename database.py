from datetime import datetime

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


SQLITE_DATABASE_URL = "sqlite:///./scavenger.db"

engine = create_engine(
    SQLITE_DATABASE_URL,
    connect_args={"check_same_thread": False},
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


class Bookmark(Base):
    __tablename__ = "bookmarks"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(unique=True, index=True)
    title: Mapped[str] = mapped_column(default="")
    summary: Mapped[str | None] = mapped_column(nullable=True)
    tags: Mapped[str | None] = mapped_column(nullable=True)
    estimated_minutes: Mapped[int | None] = mapped_column(nullable=True)
    category: Mapped[str] = mapped_column(default="其他", server_default="其他", nullable=False)
    status: Mapped[str] = mapped_column(default="unread")
    created_at: Mapped[datetime] = mapped_column(default=datetime.utcnow)


Base.metadata.create_all(bind=engine)


def _ensure_bookmark_category_column() -> None:
    columns = {column["name"] for column in inspect(engine).get_columns("bookmarks")}
    if "category" not in columns:
        with engine.begin() as connection:
            connection.execute(
                text("ALTER TABLE bookmarks ADD COLUMN category VARCHAR NOT NULL DEFAULT '其他'")
            )


_ensure_bookmark_category_column()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
