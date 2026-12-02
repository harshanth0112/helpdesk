# Public metadata and health endpoints mounted in app/main.py. The database health check probes the
# injected session and returns a generic failure to clients.

import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db.session import get_db

router = APIRouter()
logger = logging.getLogger(__name__)


# Lightweight liveness probe for load balancers and hosting health checks.
@router.get("/health", tags=["Health"])
async def health_check():
    """
    Standard application health check.
    """
    # Quick ping used by hosting platforms (Render/Railway) to verify the server is up
    return {
        "status": "healthy",
        "service": "Smart IT Helpdesk API",
        "version": "1.0.0"
    }


# Readiness probe executing SELECT 1 via db/session.py to verify PostgreSQL connectivity.
@router.get("/health/db", tags=["Health"])
def database_health_check(db: Session = Depends(get_db)):
    """
    Database connectivity check using FastAPI dependency injection.
    Safely executes a SELECT 1 ping against the database.
    """
    try:
        # Run a lightweight SELECT 1 query to confirm PostgreSQL is reachable
        result = db.execute(text("SELECT 1")).scalar()
        return {
            "status": "connected" if result == 1 else "unexpected_result",
            "database": "PostgreSQL",
            "ping": result
        }
    except Exception as exc:
        # Return 503 if the database cannot be reached
        logger.error("Database health check failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"status": "disconnected", "database": "PostgreSQL"},
        ) from None


# Root metadata endpoint for the /api/v1 prefix.
@router.get("/api/v1", tags=["API Root"])
async def api_v1_root():
    # Base info endpoint for API v1
    return {
        "message": "Welcome to Smart IT Helpdesk Management API v1",
        "docs_url": "/docs",
        "status": "operational"
    }
