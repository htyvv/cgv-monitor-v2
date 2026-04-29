"""카탈로그 엔티티 — 극장(Site), 영화(Movie), 특별관 카테고리(Category) + 변경 이력."""
from __future__ import annotations
from datetime import datetime
from typing import Optional

from sqlmodel import Field, SQLModel


class Site(SQLModel, table=True):
    site_no: str = Field(primary_key=True)               # '0013'
    name: str
    area_code: Optional[str] = None
    area_name: Optional[str] = None
    bzplc_no: Optional[str] = None
    active: bool = True
    first_seen_at: datetime = Field(default_factory=datetime.now)
    last_seen_at: datetime = Field(default_factory=datetime.now)


class Movie(SQLModel, table=True):
    mov_no: str = Field(primary_key=True)                # '30000994'
    name: str
    eng_name: Optional[str] = None
    rating_code: Optional[str] = None
    duration_min: Optional[int] = None
    poster_filename: Optional[str] = None
    active: bool = True
    first_seen_at: datetime = Field(default_factory=datetime.now)
    last_seen_at: datetime = Field(default_factory=datetime.now)


class Category(SQLModel, table=True):
    code: str = Field(primary_key=True)                  # '04' (IMAX)
    name: str
    keywords_csv: str = ""                               # 'IMAX,아이맥스'
    active: bool = True
    first_seen_at: datetime = Field(default_factory=datetime.now)
    last_seen_at: datetime = Field(default_factory=datetime.now)

    @property
    def keywords(self) -> list[str]:
        return [k for k in (self.keywords_csv or "").split(",") if k]


class CatalogChange(SQLModel, table=True):
    """카탈로그 변경 이벤트(추가/제거/이름변경) 로그.
    UI에서 '지난 갱신에 새로 등장한 영화/극장' 식으로 보여주기 위해."""

    id: Optional[int] = Field(default=None, primary_key=True)
    ts: datetime = Field(default_factory=datetime.now, index=True)
    entity_type: str                                     # 'site' | 'movie' | 'category'
    entity_id: str                                       # site_no / mov_no / code
    change_type: str                                     # 'added' | 'removed' | 'renamed'
    old_value: Optional[str] = None                      # 이름 변경 시 이전 이름
    new_value: Optional[str] = None
