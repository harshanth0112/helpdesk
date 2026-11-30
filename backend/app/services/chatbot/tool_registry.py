import json
import logging
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sqlalchemy import select

from app.models.ticket import Ticket
from app.models.category import Category
from app.models.user import User
from app.services.chatbot.knowledge_service import KnowledgeService

logger = logging.getLogger(__name__)


# Pydantic schemas for strict tool argument validation
class SearchKnowledgeBaseArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=200, description="The technical issue or question to search in the knowledge base.")


class GetMyTicketsArgs(BaseModel):
    status: Optional[str] = Field(None, max_length=20, description="Filter tickets by status: open, in_progress, resolved, closed")
    limit: Optional[int] = Field(5, ge=1, le=10, description="Max number of recent tickets to return")


class GetMyTicketDetailsArgs(BaseModel):
    ticket_id: Optional[int] = Field(None, description="Numeric ID of the ticket")
    ticket_number: Optional[str] = Field(None, max_length=50, description="Ticket number, e.g. TIK-...")


class PrepareTicketDraftArgs(BaseModel):
    title: str = Field(..., min_length=5, max_length=200, description="Brief summary of the issue")
    description: str = Field(..., min_length=10, max_length=2000, description="Detailed explanation of what happened")
    category: str = Field(..., description="Category name (e.g. Hardware, Software, Network, Access)")
    priority: str = Field("medium", description="Priority level: low, medium, high, critical")
    troubleshooting_attempted: Optional[str] = Field(None, max_length=1000, description="Summary of troubleshooting steps already tried")


class ToolRegistry:
    """
    Strict allowlist of backend tools that Gemini can call.
    Manual function dispatch ensures that no arbitrary function can be called,
    and all operations are scoped strictly to the authenticated user.
    """

    TOOLS_DECLARATION = [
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

    def __init__(self, db: Session, current_user: User):
        self.db = db
        self.current_user = current_user
        self.knowledge_service = KnowledgeService.get_instance()

    def execute_tool(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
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

    def _search_knowledge_base(self, query: str) -> Dict[str, Any]:
        """
        Run hybrid BM25 + pgvector retrieval with RRF fusion.
        Falls back to BM25-only if vector search is unavailable.
        retrieval_mode is always explicitly reported.
        """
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

    def _get_my_tickets(self, status: Optional[str] = None, limit: Optional[int] = 5) -> Dict[str, Any]:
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

    def _get_my_ticket_details(self, ticket_id: Optional[int] = None, ticket_number: Optional[str] = None) -> Dict[str, Any]:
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

    def _prepare_ticket_draft(self, draft: PrepareTicketDraftArgs) -> Dict[str, Any]:
        # Validate category against existing database categories
        cat = self.db.execute(
            select(Category).where(
                Category.name.ilike(f"%{draft.category}%"),
                Category.deleted_at.is_(None)
            )
        ).scalars().first()

        category_id = cat.id if cat else None
        category_name = cat.name if cat else draft.category

        # Ensure valid priority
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
