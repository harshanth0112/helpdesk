# Uvicorn loads the FastAPI application and its auth, ticket, admin and chatbot routers. Middleware
# applies browser origin rules, rate limits and response headers.

"""
app/main.py — FastAPI application factory.

Registered middleware:
  - CORSMiddleware (explicit allow-list from settings)
  - SlowAPI RateLimitMiddleware (per-route decorators in auth.py)

Registered routers:
  - api_router     → /health, /api/v1
  - auth_router    → /api/v1/auth/*
  - tickets_router → /api/v1/tickets/*
  - admin_router   → /api/v1/admin/*
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from app.config import settings
from app.routes.admin import router as admin_router
from app.routes.api import router as api_router
from app.routes.auth import limiter
from app.routes.auth import router as auth_router
from app.routes.chatbot import router as chatbot_router
from app.routes.tickets import router as tickets_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Warm KnowledgeService (BM25 + PDF chunk metadata) at startup so the first
    # chatbot message does not pay cold-start indexing latency.
    if settings.CHATBOT_ENABLED and settings.CHATBOT_KNOWLEDGE_BASE_ENABLED:
        try:
            from app.services.chatbot.knowledge_service import KnowledgeService
            KnowledgeService.get_instance()
        except Exception:
            pass
    yield


# Hide interactive API documentation in production.
app = FastAPI(
    title=settings.PROJECT_NAME,
    description=(
        "Smart IT Helpdesk Management System API — "
        "Phase 12: Production Deployment"
    ),
    version="12.0.0",
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    lifespan=lifespan,
)

# Attach limiter to app state so SlowAPI can find it
app.state.limiter = limiter

app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# HTTP middleware that attaches security headers to every API response.
@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """
    OWASP A02: Security Misconfiguration - Enforce security headers on all responses:
    - X-Content-Type-Options: nosniff
    - X-Frame-Options: DENY (clickjacking protection)
    - Strict-Transport-Security: max-age=31536000; includeSubDomains
    - Referrer-Policy: strict-origin-when-cross-origin
    """
    # Let the route handle the request first, then attach security headers to the response
    response = await call_next(request)
    # Apply the same MIME, framing, HTTPS and referrer protections to every route response.
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    return response


# FastAPI executes middlewares in reverse registration order, so CORSMiddleware runs
# outermost (handling preflight OPTIONS requests before rate limiting or routing).
app.add_middleware(SlowAPIMiddleware)

# Allow only approved frontend URLs (e.g. localhost:5173) to call this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=3600,
)

# Mount each router at the prefix declared in its route module:
# /health + /api/v1 (api.py), /api/v1/auth/* (auth.py), /api/v1/tickets/* (tickets.py),
# /api/v1/admin/* (admin.py), and /api/v1/chatbot/* (chatbot.py).
app.include_router(api_router)
app.include_router(auth_router)
app.include_router(tickets_router)
app.include_router(admin_router)
app.include_router(chatbot_router)


# Root endpoint returning basic API metadata and discovery URLs.
@app.get("/", tags=["Root"])
async def root():
    base = {
        "message": "Smart IT Helpdesk Management System API",
        "health": "/health",
        "v1": "/api/v1",
    }
    if not settings.is_production:
        base["docs"] = "/docs"
    return base
