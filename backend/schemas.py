from typing import Any, Dict, List, Optional
try:
    from typing import Literal
except ImportError:
    from typing_extensions import Literal
from pydantic import BaseModel, Field


class ApiResponse(BaseModel):
    code: int = 0
    message: str = "ok"
    data: Optional[Any] = None


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class AskRequest(BaseModel):
    question: str = Field(..., max_length=500)
    session_id: Optional[str] = Field(default=None, max_length=128)
    follow_up: bool = False
    rerank: bool = False
    doc_id: Optional[str] = None
    mode: Literal["qa", "hybrid", "dense"] = "qa"
    topic: Optional[str] = Field(default=None, max_length=80)
    file_type: Optional[Literal["pdf", "txt", "md"]] = None
    top_k: int = Field(default=5, ge=1, le=20)


class EvidenceItem(BaseModel):
    id: int
    chunk_id: str
    doc_id: str
    source: str
    page: Optional[int] = None
    score: float
    score_type: Literal["RRF", "COSINE"]
    ranks: Optional[Dict[str, int]] = None
    excerpt: str


class DocumentChange(BaseModel):
    action: Literal["publish", "archive", "tag"]
    topic: Optional[str] = Field(default=None, max_length=80)


class ReferenceRequest(BaseModel):
    doc_id: Optional[str] = Field(default=None, max_length=64)
    turn_id: Optional[str] = Field(default=None, max_length=64)
    evidence_no: Optional[int] = Field(default=None, ge=1)


class FeedbackRequest(ReferenceRequest):
    message: str = Field(min_length=1, max_length=1000)
