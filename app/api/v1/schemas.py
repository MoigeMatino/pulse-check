from datetime import date, datetime
from enum import Enum
from re import fullmatch
from typing import List, Literal, Optional, Union
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator


class NotificationType(str, Enum):
    EMAIL = "email"
    SMS = "sms"
    SLACK = "slack"


class UserBase(BaseModel):
    email: EmailStr
    slack_webhook: str | None = None  # optional settings: sign up without them
    phone_number: str | None = None


# Request and Response Schemas
def check_slack_webhook(value: Optional[str]) -> Optional[str]:
    from app.notify.channels import is_slack_webhook

    if value and not is_slack_webhook(value):
        raise ValueError(
            "Slack webhook must start with https://hooks.slack.com/ "
            "(Slack's incoming webhook address)"
        )
    return value or None


class UserCreate(UserBase):
    password: str

    _slack = field_validator("slack_webhook")(check_slack_webhook)

    @field_validator("password")
    def validate_password(cls, value: Optional[str]) -> Optional[str]:
        if value and (
            len(value) < 8
            or not fullmatch(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$", value)
        ):
            raise ValueError(
                "Password must be at least 8 characters, with uppercase, lowercase, \n"
                "and digits"
            )
        return value

    @field_validator("phone_number")
    def validate_phone_number(cls, value: Optional[str]) -> Optional[str]:
        if value and not fullmatch(r"^\+\d{10,15}$", value):
            raise ValueError("Phone number must be in format +1234567890")
        return value


class UserRead(UserBase):
    id: UUID
    is_active: bool = True

    class Config:
        from_attributes = True


class UserUpdate(BaseModel):
    email: Optional[EmailStr] = None
    password: Optional[str] = None
    slack_webhook: Optional[str] = None
    phone_number: Optional[str] = None
    is_active: Optional[bool] = None

    _slack = field_validator("slack_webhook")(check_slack_webhook)

    @field_validator("is_active", mode="before")
    def normalize_bool(cls, v):
        """Convert int (0/1) to bool if needed"""
        return bool(v) if isinstance(v, int) else v

    @field_validator("password")
    def validate_password(cls, value: Optional[str]) -> Optional[str]:
        if value and (
            len(value) < 8
            or not fullmatch(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).+$", value)
        ):
            raise ValueError(
                "Password must be at least 8 characters, with uppercase, lowercase,\n"
                "and digits"
            )
        return value

    @field_validator("phone_number")
    def validate_phone_number(cls, value: Optional[str]) -> Optional[str]:
        if value and not fullmatch(r"^\+\d{10,15}$", value):
            raise ValueError("Phone number must be in format +1234567890")
        return value


class WebsiteBase(BaseModel):
    user_id: UUID
    url: str  # Base has str, not HttpUrl, for DB compatibility
    name: str
    check_interval: Optional[int] = 300  # Default 5 minutes (300 seconds)
    is_active: Union[int, bool] = True  # Accept int or bool, normalize later
    ssl_check_enabled: Union[int, bool] = True
    check_type: Optional[str] = "http"  # Default to HTTP check

    @field_validator("is_active", "ssl_check_enabled", mode="before")
    def normalize_bool(cls, v):
        """Convert int (0/1) to bool if needed"""
        return bool(v) if isinstance(v, int) else v


class WebsiteCreate(WebsiteBase):
    url: HttpUrl
    # Always the signed-in user; accepted and ignored for older clients.
    user_id: Optional[UUID] = None


class WebsiteRead(WebsiteBase):
    id: UUID
    created_at: datetime
    ssl_expiry_date: Optional[datetime]
    ssl_last_checked: Optional[datetime]
    warning_threshold_days: int
    uptime_last_checked: Optional[datetime]

    class Config:
        from_attributes = True


class PaginatedWebsiteReadResponse(BaseModel):
    data: List[WebsiteRead]
    next_cursor: Optional[str] = None
    has_next: bool = False  # More logs available?


class WebsiteUpdate(BaseModel):
    url: Optional[HttpUrl] = None
    name: Optional[str] = None
    # check_interval: Optional[int] = None # on pause until we introduce
    # tiered offerings, for now we take a 'determined-by-us' approach
    is_active: Optional[Union[int, bool]] = None
    ssl_check_enabled: Optional[Union[int, bool]] = None
    check_type: Optional[str] = "http"

    @field_validator("is_active", "ssl_check_enabled", mode="before")
    def normalize_bool(cls, v):
        return bool(v) if isinstance(v, int) else v


class WebsiteSearchResponse(BaseModel):
    data: List[WebsiteRead]
    next_cursor: Optional[str] = None  # Using id as cursor
    has_next: bool = False


class SSLStatusResponse(BaseModel):
    valid: bool
    expiry_date: datetime | None = None
    days_remaining: int | None = None
    issuer: str | None = None
    needs_renewal: bool | None = None
    error: str | None = None

    class Config:
        from_attributes = True


class SSLLogResponse(BaseModel):
    id: int
    website_id: UUID
    valid_until: datetime | None = None
    issuer: str | None = None
    is_valid: bool
    error: str | None = None
    timestamp: datetime

    class Config:
        from_attributes = True


# New wrapper model for paginated response
class PaginatedSSLLogResponse(BaseModel):
    data: List[SSLLogResponse]
    next_cursor: Optional[int] = None
    has_next: bool = False


class UptimeLogResponse(BaseModel):
    id: int
    website_id: UUID
    timestamp: datetime
    is_up: bool
    refused: bool = False  # answered 401, 403 or 429: neither up nor down
    status_code: Optional[int]
    response_time: Optional[float]
    error_message: Optional[str]

    class Config:
        from_attributes = True


class PaginatedUptimeLogResponse(BaseModel):
    data: List[UptimeLogResponse]
    next_cursor: Optional[datetime] = None
    has_next: bool = False  # More logs available?


class APIKeyCreate(BaseModel):
    name: str = Field(default="API key", min_length=1, max_length=100)
    scope: Literal["read", "write"] = "read"
    expires_in_days: Optional[int] = Field(default=90, ge=1, le=365)  # None: never


class APIKeyRead(BaseModel):
    """A token as it's listed: never the secret, only its first characters."""

    id: UUID
    name: str
    prefix: str
    scope: str
    is_active: bool
    created_at: datetime
    expires_at: Optional[datetime]
    last_used_at: Optional[datetime]

    class Config:
        from_attributes = True


class APIKeyResponse(APIKeyRead):
    """The answer when a token is made: the only time the token itself is sent."""

    key: str


class IncidentRead(BaseModel):
    """One incident, with its state and how long it lasted (or has lasted)."""

    id: int
    website_id: UUID
    website_name: str
    website_url: str
    kind: str  # "down" or "ssl"
    state: str  # "open", "recovering" or "resolved"
    started_at: datetime
    last_failed_at: datetime
    recovered_at: Optional[datetime]
    resolved_at: Optional[datetime]
    duration_seconds: int  # until recovery or stopped checks, else until now
    ended_by: Optional[str] = None  # "recovery" or "checks_stopped"; None if ongoing
    times_down: int
    failed_checks: int
    last_error: Optional[str]
    last_status_code: Optional[int]
    alerts: List["AlertRead"] = []
    explanation: Optional["ExplanationRead"] = None


class EvidenceRead(BaseModel):
    id: str  # E1, E2...
    text: str


class ExplanationRead(BaseModel):
    """The AI explainer's answer about an incident (the newest one).

    status is pending (being written), done, or failed (error says why);
    the answer's fields are set only when it is done.
    """

    status: str
    created_at: datetime
    model: str
    error: Optional[str] = None
    what_happened: Optional[str] = None
    likely_cause: Optional[str] = None
    cause: Optional[str] = None  # one of app.explainer.claude.Cause
    check_first: List[str] = []
    confidence: Optional[str] = None  # low, medium or high
    unsure_because: Optional[str] = None
    cited: List[EvidenceRead] = []  # the evidence it relied on, in its order


class AlertRead(BaseModel):
    """A message sent (or tried) about an incident, e.g. email at 14:06."""

    channel: str
    kind: str
    status: str  # pending, sent or failed
    sent_at: Optional[datetime]
    error: Optional[str]


class IncidentList(BaseModel):
    data: List[IncidentRead]
    explainer_enabled: bool = False  # whether "Explain again" can work


class ChannelPreference(BaseModel):
    enabled: bool
    threshold_minutes: int


class NotificationPreferencesRead(BaseModel):
    email: ChannelPreference
    slack: ChannelPreference
    slack_webhook_set: bool  # Slack only sends once a webhook is set


class ChannelPreferenceUpdate(BaseModel):
    enabled: Optional[bool] = None
    # 0 alerts on the first failed check. Alerts are decided at each check
    # (every 5 minutes), so a threshold takes effect at the first check after it.
    threshold_minutes: Optional[int] = Field(default=None, ge=0, le=24 * 60)


class NotificationPreferencesUpdate(BaseModel):
    email: Optional[ChannelPreferenceUpdate] = None
    slack: Optional[ChannelPreferenceUpdate] = None


# --- Dashboard: one response for every panel, for one time range -------------


class CheckRead(BaseModel):
    """One check, as a snapshot lists it (#218)."""

    website_id: UUID
    timestamp: datetime
    is_up: bool
    refused: bool = False
    status_code: Optional[int]
    response_time: Optional[int]
    error_message: Optional[str]
    connect_ms: Optional[int] = None
    tls_ms: Optional[int] = None
    wait_ms: Optional[int] = None
    download_ms: Optional[int] = None

    class Config:
        from_attributes = True


class CheckList(BaseModel):
    checks: list[CheckRead]
    truncated: bool  # more checks than one answer gives


class DashboardPhases(BaseModel):
    connect_ms: Optional[int]  # address lookup and connecting
    tls_ms: Optional[int]  # the secure handshake; None over plain http
    wait_ms: Optional[int]  # request sent until the answer starts
    download_ms: Optional[int]  # the rest of the answer


class DashboardPoint(BaseModel):
    start: datetime
    checks: int
    failed: int
    avg_ms: Optional[int]  # None when there were no successful checks
    max_ms: Optional[int]
    # Each site's own points only (the summary's combined series has none):
    median_ms: Optional[int] = None  # the median of the bucket's good checks
    usual_ms: Optional[int] = None  # the site's usual for these hours of the day
    ratio: Optional[float] = None  # median / usual; None without enough of either
    unusual: Optional[bool] = None  # this bucket was slower than usual
    # Where the bucket's time went (#203): each phase's median, or None when
    # no check in it measured phases.
    phases: Optional[DashboardPhases] = None


class DashboardSpeed(BaseModel):
    state: str  # learning (no usual yet), usual or unusual
    peak_ratio: Optional[float]  # the slowest bucket against its usual
    peak_at: Optional[datetime]
    since: Optional[datetime]  # when the current unusual run began; None if over


class DashboardRenewal(BaseModel):
    at: datetime  # when the new certificate was first seen
    days_left: int  # how many days the old one had left then
    issuer: Optional[str]


class DashboardCertificateSeen(BaseModel):
    seen: datetime  # when PulseCheck first saw it
    expires: datetime
    issuer: Optional[str]


class DashboardShorterLimit(BaseModel):
    days: int  # the longest its next certificate may last
    since: date  # when that limit started


class DashboardCertificateDetails(BaseModel):
    """The Certificates page's facts about one site (#206). Checks before
    1 January 2027 didn't keep the key, version or names: those are empty."""

    issuer: Optional[str]  # "E5"
    issuer_org: Optional[str]  # "Let's Encrypt"
    key: Optional[str]  # "ECDSA P-256"
    tls_version: Optional[str]  # "TLSv1.3"
    names: List[str]
    lifetime_days: Optional[int]  # how long each certificate lasts
    next_renewal_at: Optional[datetime]  # only when on track
    renewals_this_year: int
    renewed_days_left: Optional[List[int]]  # [fewest, most] this year
    invalid_times: int  # certificate incidents in the last year
    invalid_seconds: int  # how long in all
    shorter_limit: Optional[DashboardShorterLimit]  # its next one must be shorter


class DashboardRenewalWatch(BaseModel):
    state: str  # learning, on_track, late or unknown
    usual_days_left: Optional[int]  # the median of the renewals below
    late_by_days: Optional[int]  # only when late
    renewals: List[DashboardRenewal]  # the latest, oldest first
    # The certificates of the last year, oldest first: the timeline (#206)
    certificates: List[DashboardCertificateSeen] = []
    details: Optional[DashboardCertificateDetails] = None


class DashboardCertificate(BaseModel):
    valid: Optional[bool]  # None: not checked yet
    days_left: Optional[int]
    warning_days: int
    error: Optional[str]
    check_enabled: bool  # off: the owner stopped certificate checks for this site
    renewal: DashboardRenewalWatch


class DashboardIncident(BaseModel):
    id: int
    kind: str
    state: str
    started_at: datetime
    times_down: int


class DashboardSite(BaseModel):
    id: UUID
    name: str
    url: str
    status: str  # down, recovering, refusing, waiting, up or paused
    status_since: Optional[datetime]  # None while paused
    last_checked: Optional[datetime]
    last_error: Optional[str]
    checks: int
    uptime_percent: Optional[float]  # None: no checks in the range
    response_ms_p50: Optional[int]
    response_ms_p95: Optional[int]
    certificate: DashboardCertificate
    open_incidents: List[DashboardIncident]
    series: List[DashboardPoint]
    speed: DashboardSpeed
    recent_checks: List[bool]  # the latest checks, oldest first; True = good


class DashboardSummary(BaseModel):
    sites: int
    by_status: dict[str, int]
    checks: int
    uptime_percent: Optional[float]
    open_incidents: int
    certificates_needing_attention: int
    renewals_late: int  # certificates past their usual renewal point
    series: List[DashboardPoint]  # all sites together


class Dashboard(BaseModel):
    range: str
    start: datetime
    end: datetime
    bucket_seconds: int
    generated_at: datetime
    summary: DashboardSummary
    sites: List[DashboardSite]


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str

    @field_validator("password")
    def validate_password(cls, value: str) -> str:
        return UserCreate.validate_password(value)
