# Backend allowlist for model-requested tools. ChatbotService passes names and arguments with the
# current user context. Valid handlers return search results, owned ticket data or a draft.

import logging
from typing import Any, ClassVar

from app.models.category import Category
from app.models.ticket import Ticket
from app.models.user import User
from app.services.chatbot.knowledge_service import KnowledgeService
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


# Pydantic schemas for strict tool argument validation
# Pydantic schema validating arguments for the search_knowledge_base tool.
class SearchKnowledgeBaseArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=200, description="The technical issue or question to search in the knowledge base.")


# Pydantic schema validating arguments for the get_my_tickets tool.
class GetMyTicketsArgs(BaseModel):
    status: str | None = Field(None, max_length=20, description="Filter tickets by status: open, in_progress, resolved, closed")
    limit: int | None = Field(5, ge=1, le=10, description="Max number of recent tickets to return")


# Pydantic schema validating arguments for the get_my_ticket_details tool.
class GetMyTicketDetailsArgs(BaseModel):
    ticket_id: int | None = Field(None, description="Numeric ID of the ticket")
    ticket_number: str | None = Field(None, max_length=50, description="Ticket number, e.g. TIK-...")


# Pydantic schema validating arguments for the prepare_ticket_draft tool.
class PrepareTicketDraftArgs(BaseModel):
    title: str = Field(..., min_length=5, max_length=200, description="Brief summary of the issue")
    description: str = Field(..., min_length=10, max_length=2000, description="Detailed explanation of what happened")
    category: str = Field(..., description="Category name (e.g. Hardware, Software, Network, Access)")
    priority: str = Field("medium", description="Priority level: low, medium, high, critical")
    troubleshooting_attempted: str | None = Field(None, max_length=1000, description="Summary of troubleshooting steps already tried")


# Allowlisted tool dispatcher scoping all database/knowledge operations to current_user.
class ToolRegistry:
    """
    Strict allowlist of backend tools that Gemini can call.
    Manual function dispatch ensures that no arbitrary function can be called,
    and all operations are scoped strictly to the authenticated user.
    """

    # JSON schemas describing the 4 tools the AI model is allowed to call
    TOOLS_DECLARATION: ClassVar[list[dict[str, Any]]] = [
        {
            "name": "search_knowledge_base",
            "description": "Search the official IT Helpdesk Knowledge Base PDF for troubleshooting steps, policy guides, and common solutions.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "query": {
                        "type": "STRING",
                        "description": "The search query, e.g. 'Wi-Fi connection failed', 'VPN timeout', 'printer offline'."
                    }
                },
                "required": ["query"]
            }
        },
        {
            "name": "get_my_tickets",
            "description": "Retrieve the current authenticated user's helpdesk tickets to check status, updates, and assignments.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "status": {
                        "type": "STRING",
                        "description": "Optional status filter: 'open', 'in_progress', 'resolved', 'closed'."
                    },
                    "limit": {
                        "type": "INTEGER",
                        "description": "Number of tickets to return (1-10, default 5)."
                    }
                }
            }
        },
        {
            "name": "get_my_ticket_details",
            "description": "Retrieve detailed information about a specific ticket belonging to the authenticated user.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "ticket_id": {
                        "type": "INTEGER",
                        "description": "The internal ID of the ticket."
                    },
                    "ticket_number": {
                        "type": "STRING",
                        "description": "The ticket number, e.g. TIK-202611-0001."
                    }
                }
            }
        },
        {
            "name": "prepare_ticket_draft",
            "description": "Prepare a structured support ticket draft for the user to review. DOES NOT create the ticket in the database. Ticket creation requires explicit user confirmation.",
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "title": {
                        "type": "STRING",
                        "description": "Clear subject line for the ticket."
                    },
                    "description": {
                        "type": "STRING",
                        "description": "Detailed description of the issue."
                    },
                    "category": {
                        "type": "STRING",
                        "description": "Category name, e.g. Hardware, Software, Network, Access."
                    },
                    "priority": {
                        "type": "STRING",
                        "description": "Priority: low, medium, high, critical."
                    },
                    "troubleshooting_attempted": {
                        "type": "STRING",
                        "description": "Steps already attempted by the user."
                    }
                },
                "required": ["title", "description", "category"]
            }
        }
    ]

    # Store DB session, authenticated user, and KnowledgeService singleton for tool handlers.
    def __init__(
        self,
        db: Session,
        current_user: User,
        prefetched_retrieval: tuple[str, dict[str, Any]] | None = None,
    ):
        self.db = db
        self.current_user = current_user
        self.knowledge_service = KnowledgeService.get_instance()
        self._prefetched_query: str | None = (
            prefetched_retrieval[0].strip().lower() if prefetched_retrieval else None
        )
        self._prefetched_result: dict[str, Any] | None = (
            prefetched_retrieval[1] if prefetched_retrieval else None
        )

    # Validate model-proposed names and arguments on the server before running an allowlisted handler
    # in the current user context. Return structured results the provider can rephrase.
    def execute_tool(self, tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
        """
        Validates arguments with Pydantic and executes the approved function.
        Never executes arbitrary code or unapproved tools.
        """
        logger.info(f"Executing approved tool '{tool_name}' for user_id={self.current_user.id}")

        if tool_name == "search_knowledge_base":
            parsed = SearchKnowledgeBaseArgs(**args)
            return self._search_knowledge_base(parsed.query)

        elif tool_name == "get_my_tickets":
            parsed = GetMyTicketsArgs(**args)
            return self._get_my_tickets(parsed.status, parsed.limit)

        elif tool_name == "get_my_ticket_details":
            parsed = GetMyTicketDetailsArgs(**args)
            return self._get_my_ticket_details(parsed.ticket_id, parsed.ticket_number)

        elif tool_name == "prepare_ticket_draft":
            parsed = PrepareTicketDraftArgs(**args)
            return self._prepare_ticket_draft(parsed)

        else:
            return {"error": f"Tool '{tool_name}' is not authorized or permitted."}

    # Query Hybrid RAG via KnowledgeService and format top chunks for the AI follow-up turn.
    def _search_knowledge_base(self, query: str) -> dict[str, Any]:
        """
        Run hybrid BM25 + pgvector retrieval with RRF fusion.
        Reuses the current turn's pre-fetched Hybrid RAG result when the query matches.
        Falls back to BM25-only if vector search is unavailable.
        retrieval_mode is always explicitly reported.
        """
        normalized = query.strip().lower()
        if (
            self._prefetched_result is not None
            and self._prefetched_query is not None
            and normalized == self._prefetched_query
        ):
            retrieval = self._prefetched_result
        else:
            retrieval = self.knowledge_service.search(query=query, db=self.db)
        chunks = retrieval.get("chunks", [])
        mode   = retrieval.get("retrieval_mode", "unknown")

        if not chunks:
            return {
                "found": False,
                "retrieval_mode": mode,
                "message": "The knowledge base does not contain matching articles for this query."
            }
        return {
            "found": True,
            "retrieval_mode": mode,
            "latency_ms": retrieval.get("latency_ms"),
            "articles": [
                {
                    "title":   c.get("section_title", ""),
                    "section": c.get("section_name", ""),
                    "pages":   c.get("pages", []),
                    "content": c["content"][:800],
                    "rrf_score": c.get("rrf_score"),
                }
                for c in chunks
            ]
        }

    # Return recent tickets owned by current_user, optionally filtered by status.
    def _get_my_tickets(self, status: str | None = None, limit: int | None = 5) -> dict[str, Any]:
        # Scope strictly to requester_id == current_user.id so the AI cannot read other users' tickets.
        query = select(Ticket).where(
            Ticket.requester_id == self.current_user.id,
            Ticket.deleted_at.is_(None)
        )
        if status:
            query = query.where(Ticket.status == status.lower())

        query = query.order_by(Ticket.created_at.desc()).limit(limit or 5)
        tickets = self.db.execute(query).scalars().all()

        return {
            "total_found": len(tickets),
            "tickets": [
                {
                    "id": t.id,
                    "ticket_number": t.ticket_number,
                    "title": t.title,
                    "status": t.status,
                    "priority": t.priority,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                    "category": t.category.name if t.category else "General"
                }
                for t in tickets
            ]
        }

    # Return full details for one ticket owned by current_user by numeric ID or ticket_number.
    def _get_my_ticket_details(self, ticket_id: int | None = None, ticket_number: str | None = None) -> dict[str, Any]:
        # Enforce ownership at the query level to prevent IDOR via model-supplied ticket IDs.
        query = select(Ticket).where(
            Ticket.requester_id == self.current_user.id,
            Ticket.deleted_at.is_(None)
        )
        if ticket_id:
            query = query.where(Ticket.id == ticket_id)
        elif ticket_number:
            query = query.where(Ticket.ticket_number == ticket_number.strip())
        else:
            return {"error": "Must provide ticket_id or ticket_number."}

        ticket = self.db.execute(query).scalars().first()
        if not ticket:
            return {"error": "Ticket not found or you do not have permission to access it."}

        return {
            "id": ticket.id,
            "ticket_number": ticket.ticket_number,
            "title": ticket.title,
            "description": ticket.description,
            "status": ticket.status,
            "priority": ticket.priority,
            "category": ticket.category.name if ticket.category else "General",
            "assigned_to": ticket.assigned_to,
            "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
            "resolved_at": ticket.resolved_at.isoformat() if ticket.resolved_at else None,
            "resolution_notes": ticket.resolution_notes
        }

    # Return draft data for TicketDraftCard. Actual creation happens in the authenticated confirmation
    # endpoint in backend/app/routes/chatbot.py (POST /tickets/confirm -> ticket_service.create_ticket).
    def _prepare_ticket_draft(self, draft: PrepareTicketDraftArgs) -> dict[str, Any]:
        # Match the model's category name to an active Category row so the UI can submit a valid category_id.
        cat = self.db.execute(
            select(Category).where(
                Category.name.ilike(f"%{draft.category}%"),
                Category.deleted_at.is_(None)
            )
        ).scalars().first()

        category_id = cat.id if cat else None
        category_name = cat.name if cat else draft.category

        priority = draft.priority.lower()
        if priority not in ("low", "medium", "high", "critical"):
            priority = "medium"

        return {
            "status": "draft_prepared",
            "requires_confirmation": True,
            "ticket_draft": {
                "title": draft.title,
                "description": draft.description,
                "category_id": category_id,
                "category_name": category_name,
                "priority": priority,
                "troubleshooting_attempted": draft.troubleshooting_attempted
            },
            "confirmation_message": (
                "I have prepared a draft support ticket for you. "
                "Please review the details above and click 'Confirm & Create Ticket' to submit it to IT support."
            )
        }
