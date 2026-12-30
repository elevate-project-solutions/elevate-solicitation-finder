from dataclasses import dataclass
from enum import StrEnum

class ReviewStatus(StrEnum):
    OPEN = "open"
    IN_REVIEW = "in_review"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"

class ReviewIssueType(StrEnum):
    NO_DOCUMENTS = "no_documents_discovered"
    DISCOVERY_FAILED = "discovery_failed"
    DOWNLOAD_BLOCKED = "download_blocked"
    DOWNLOAD_FAILED = "download_failed"
    UNSUPPORTED_DOCUMENT = "unsupported_document"
    PORTAL_ACCESS_REQUIRED = "portal_access_required"
    ARCHIVE_INCOMPLETE = "archive_incomplete"
    ADDENDUM_REFRESH_FAILED = "addendum_refresh_failed"

@dataclass(frozen=True)
class ReviewObservation:
    solicitation_id: int
    issue_key: str
    issue_type: ReviewIssueType
    evidence: str
    document_id: int | None = None
    document_version_id: int | None = None
    external_link_id: int | None = None