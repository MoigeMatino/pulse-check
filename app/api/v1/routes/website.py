from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session

from app.api.v1.models import IncidentKind, User
from app.api.v1.schemas import (
    PaginatedUptimeLogResponse,
    PaginatedWebsiteReadResponse,
    WebsiteCreate,
    WebsiteRead,
    WebsiteSearchResponse,
    WebsiteUpdate,
)
from app.auth import get_current_user
from app.dependencies.db import get_db
from app.incidents import end_unwatched
from app.tasks.ssl_checker import check_ssl_status_task
from app.utils.crud import (
    create_website,
    delete_website,
    fetch_uptime_logs,
    get_all_websites,
    get_website_by_id,
    get_website_by_url,
    search_websites,
    update_website,
)
from app.utils.generic import normalize_url
from app.utils.network import BlockedAddressError, refuse_private_url

router = APIRouter(prefix="/websites", tags=["websites"])

ALREADY_EXISTS = "A website with this URL already exists in your account"


def ensure_checkable(url: str) -> None:
    try:
        refuse_private_url(url)
    except BlockedAddressError as e:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e)
        )


def check_certificate_soon(background: BackgroundTasks, website) -> None:
    """Check the certificate now instead of at the next daily run, which can be
    a day away. After the answer is sent, so adding a site stays fast."""
    if (
        website.is_active
        and website.ssl_check_enabled
        and website.url.startswith("https:")
    ):
        background.add_task(check_ssl_status_task.delay, website.url, str(website.id))


@router.post("/", response_model=WebsiteRead, status_code=status.HTTP_201_CREATED)
def create_website_endpoint(
    website: WebsiteCreate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WebsiteRead:
    """
    Register a new website for uptime monitoring
    """
    ensure_checkable(website.url)
    # Only this user's websites count: others may watch the same site.
    if get_website_by_url(db, website.url, current_user.id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=ALREADY_EXISTS
        )
    website.user_id = current_user.id  # Associate the website with the current user
    try:
        created = create_website(db, website)
    except IntegrityError:
        # Two requests raced past the check; the database constraint caught it.
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=ALREADY_EXISTS
        )
    check_certificate_soon(background, created)
    return created


@router.get("/", response_model=PaginatedWebsiteReadResponse)
def get_websites_endpoint(
    cursor: Optional[UUID] = Query(None),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaginatedWebsiteReadResponse:
    """
    Get all registered websites
    """
    result = get_all_websites(db, user_id=current_user.id, cursor=cursor, limit=limit)
    return PaginatedWebsiteReadResponse(**result)


@router.get("/search", response_model=WebsiteSearchResponse)
def search_websites_endpoint(
    q: str = Query(..., description="Search term for url or name"),
    cursor: Optional[UUID] = Query(None),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WebsiteSearchResponse:
    """
    Search websites by url or name with cursor pagination.
    """
    result = search_websites(
        db, query=q, user_id=current_user.id, cursor=cursor, limit=limit
    )
    return WebsiteSearchResponse(**result)


@router.get("/{website_id}", response_model=WebsiteRead)
def get_single_website_endpoint(
    website_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WebsiteRead:
    """
    Get website by its id
    """
    website = get_website_by_id(db, website_id, current_user.id)
    if not website:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found"
        )
    return website


@router.get("/{website_id}/uptime-logs", response_model=PaginatedUptimeLogResponse)
def get_uptime_logs(
    website_id: UUID,
    after: Optional[datetime] = Query(None),
    limit: int = Query(10, ge=1, le=100),
    is_up: Optional[bool] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PaginatedUptimeLogResponse:
    website = get_website_by_id(db, website_id, current_user.id)
    if not website:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Website not found"
        )
    result = fetch_uptime_logs(db, website_id, after=after, limit=limit, is_up=is_up)
    return PaginatedUptimeLogResponse(**result)


@router.patch("/{website_id}", response_model=WebsiteRead)
def update_website_endpoint(
    website_id: UUID,
    website_update: WebsiteUpdate,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> WebsiteRead:
    """
    Update website details (e.g., toggle is_active)
    """
    update_data = website_update.model_dump(exclude_unset=True)
    if "url" in update_data:
        update_data["url"] = normalize_url(update_data["url"])
        ensure_checkable(update_data["url"])
        same_url = get_website_by_url(db, update_data["url"], current_user.id)
        if same_url and same_url.id != website_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=ALREADY_EXISTS
            )
    try:
        updated_website = update_website(db, website_id, update_data, current_user.id)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=ALREADY_EXISTS
        )
    if not updated_website:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Website with id {website_id} not found",
        )
    # Checks that stop would leave a failing incident open for ever (#142).
    stopped = []
    if update_data.get("is_active") is False:
        stopped = [IncidentKind.DOWN, IncidentKind.SSL]
    elif update_data.get("ssl_check_enabled") is False:
        stopped = [IncidentKind.SSL]
    if stopped and end_unwatched(db, website_id, stopped, datetime.now(timezone.utc)):
        db.commit()
        db.refresh(updated_website)
    # Checks resumed, certificate checks back on, or a new address: what we
    # knew about the certificate is stale or missing.
    if (
        update_data.get("is_active") is True
        or update_data.get("ssl_check_enabled") is True
        or "url" in update_data
    ):
        check_certificate_soon(background, updated_website)
    return updated_website


@router.delete("/{website_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_website_endpoint(
    website_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    Delete a website
    """
    success = delete_website(db, website_id, current_user.id)
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Website with id {website_id} not found",
        )
    return None
