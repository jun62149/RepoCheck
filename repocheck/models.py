from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


FindingContext = Literal[
    "documentation", "usage", "test_fixture", "synthetic_test", "rule_definition",
    "container", "platform_fallback", "runtime",
]


class ScanRequest(BaseModel):
    url: str = Field(min_length=1, max_length=256)


class Repository(BaseModel):
    url: str
    owner: str
    name: str


class Finding(BaseModel):
    category: Literal["windows_script", "hardcoded_path", "sensitive_information"]
    severity: Literal["info", "low", "medium", "high"]
    certainty: Literal["observed", "suspected"]
    confidence: Literal["high", "medium", "low"] | None = None
    disposition: Literal["actionable", "review", "context_only"] = "review"
    context: FindingContext | None = None
    rule_id: str
    path: str
    line: int | None = None
    file_type: str | None = None
    evidence: str
    message: str


class Readme(BaseModel):
    path: str
    rule_id: Literal["INV001"] = "INV001"
    section_rule_id: Literal["INV002"] = "INV002"
    sections: list[Literal["installation", "configuration", "startup"]] | None = None
    section_evidence: dict[str, list[Literal["heading", "command"]]] | None = None


class ProjectFile(BaseModel):
    path: str
    kind: str
    rule_id: Literal["INV003", "INV004", "INV005", "INV006"]


class Completeness(BaseModel):
    readmes: list[Readme] = Field(default_factory=list)
    dependency_manifests: list[ProjectFile] = Field(default_factory=list)
    startup_entries: list[ProjectFile] = Field(default_factory=list)
    cross_platform_files: list[ProjectFile] = Field(default_factory=list)


class Coverage(BaseModel):
    entries_seen: int = 0
    regular_files_seen: int = 0
    files_read: int = 0
    text_files_scanned: int = 0
    bytes_read: int = 0
    tree_complete: bool = False
    skipped: dict[str, int] = Field(default_factory=dict)


class Notice(BaseModel):
    code: str
    message: str


class ScanResult(BaseModel):
    status: Literal["completed", "partial", "failed"]
    repository: Repository | None = None
    commit_sha: str | None = None
    started_at: datetime
    finished_at: datetime
    coverage: Coverage = Field(default_factory=Coverage)
    completeness: Completeness = Field(default_factory=Completeness)
    findings: list[Finding] = Field(default_factory=list)
    warnings: list[Notice] = Field(default_factory=list)
    error: Notice | None = None
