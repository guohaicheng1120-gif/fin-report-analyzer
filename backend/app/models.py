from datetime import datetime
from typing import List, Optional

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base

# MySQL 的 TEXT 最大 64KB，分析报告和原文分块使用 LONGTEXT 更稳妥
LongText = Text().with_variant(LONGTEXT(), "mysql")


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    avatar_key: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)

    reports: Mapped[List["Report"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )


class Report(Base):
    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    filename: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(512))
    file_size: Mapped[int] = mapped_column(Integer, default=0)

    company_name: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    full_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stock_code: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    page_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # pending -> processing -> done / failed
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    progress: Mapped[str] = mapped_column(String(255), default="等待处理")
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    financials: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    indicators: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    risks: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    business_profile: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    analysis: Mapped[Optional[str]] = mapped_column(LongText, nullable=True)

    parse_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    user: Mapped[Optional[User]] = relationship(back_populates="reports")
    chunks: Mapped[List["TextChunk"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", passive_deletes=True
    )
    chat_messages: Mapped[List["ChatMessageRecord"]] = relationship(
        back_populates="report", cascade="all, delete-orphan", passive_deletes=True
    )


class TextChunk(Base):
    """财报原文分块，用于检索增强问答（RAG）。"""

    __tablename__ = "text_chunks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    page: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(LongText)

    report: Mapped[Report] = relationship(back_populates="chunks")


class ChatMessageRecord(Base):
    """财报智能问答（RAG）持久化历史记录。"""

    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("reports.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    role: Mapped[str] = mapped_column(String(16))  # user | assistant
    content: Mapped[str] = mapped_column(LongText)
    sources: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    retrieval_mode: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)

    report: Mapped[Report] = relationship(back_populates="chat_messages")


class TaskLog(Base):
    """财报抓取、解析、报告生成与批量操作日志（按用户隔离）。"""

    __tablename__ = "task_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True
    )
    report_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(32), index=True)  # upload | cninfo_fetch | parse | reanalyze | business_profile | delete
    target: Mapped[str] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(16), default="success")  # queued | success | failed
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    detail: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, index=True)
