from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ReportBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    filename: str
    file_size: int
    company_name: Optional[str] = None
    stock_code: Optional[str] = None
    year: Optional[int] = None
    page_count: Optional[int] = None
    status: str
    progress: str
    error: Optional[str] = None
    parse_seconds: Optional[float] = None
    total_seconds: Optional[float] = None
    created_at: datetime


class ReportDetail(ReportBrief):
    full_name: Optional[str] = None
    unit: Optional[str] = None
    financials: Optional[Dict[str, Any]] = None
    indicators: Optional[Dict[str, Any]] = None
    risks: Optional[List[Dict[str, Any]]] = None
    business_profile: Optional[Dict[str, Any]] = None
    analysis: Optional[str] = None


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    history: List[ChatMessage] = []


class ChatSource(BaseModel):
    page: int
    content: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: List[ChatSource]


class CompanyBrief(BaseModel):
    stock_code: str
    company_name: Optional[str]
    years: List[int]
    report_count: int


class SystemInfo(BaseModel):
    app_name: str
    llm_configured: bool
    llm_model: str
    storage_backend: str
    task_mode: str
    database: str


class AuthRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=32)
    password: str = Field(..., min_length=6, max_length=64)


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    avatar_url: Optional[str] = None
    created_at: datetime


class ChangePasswordRequest(BaseModel):
    old_password: str = Field(..., min_length=1, max_length=64)
    new_password: str = Field(..., min_length=6, max_length=64)


class TaskLogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_id: Optional[int] = None
    action: str
    target: str
    status: str
    duration_seconds: Optional[float] = None
    detail: Optional[str] = None
    created_at: datetime


class BatchIdsRequest(BaseModel):
    ids: List[int] = Field(..., min_length=1, max_length=100)


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserInfo
