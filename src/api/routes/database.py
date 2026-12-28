import logging

from fastapi import APIRouter, HTTPException, Query

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/ready")
def readiness_check():
    """Readiness probe that also verifies the configured business database."""
    import os

    if os.getenv("BUSINESS_DATABASE_TYPE", "sqlite").lower() != "mysql":
        return {"status": "ready", "business_database": "sqlite"}
    try:
        from infrastructure.repositories.mysql import database_healthcheck

        return database_healthcheck()
    except Exception as error:
        logger.error("Business database readiness check failed: %s", error)
        raise HTTPException(status_code=503, detail="Business database is not ready") from error


@router.get("/database/tables")
def database_tables():
    """List tables for the local read-only database learning page."""
    from infrastructure.repositories.mysql import list_database_tables

    return {"tables": list_database_tables()}


@router.get("/database/tables/{table}")
def database_table_rows(
    table: str,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    order_alias: str | None = None,
):
    """Return a read-only page; arbitrary SQL and write operations are not exposed."""
    from infrastructure.repositories.mysql import browse_database_table

    try:
        return browse_database_table(table, limit, offset, order_alias)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
