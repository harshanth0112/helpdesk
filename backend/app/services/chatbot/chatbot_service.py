# Orchestrates a live turn for routes/chatbot.py. Owned database state, hybrid search, prompt assembly,
# provider failover, scoped tools and output filtering converge in the reply returned to the browser.

"""
chatbot_service.py — End-to-end chatbot orchestration using Hybrid RAG.

Pipeline per user message:
  1. Validate conversation ownership + expiry
  2. Batch touch last_activity_at, auto-title, and persist user message (1 commit)
  3. Run Hybrid RAG: BM25 + pgvector (concurrently embedding + BM25)
  4. Fetch bounded recent message history (no full lazy-load)
  5. Format bounded system instruction + RRF-fused reference context
  6. Query / stream LLM provider with approved tool registry declarations
  7. Dispatch approved tools (strict allowlist, turn-scoped RAG reuse, Pydantic-validated args)
  8. Follow-up with provider on tool results if tool calls occurred
  9. Sanitize model output (strip XSS, scripts, raw HTML)
  10. Persist assistant message
  11. Return or stream response with ticket_draft and source citations
"""
import json
import logging
import time
from typing import Any, Iterator

from app.config import settings
from app.core.exceptions import ResourceNotFoundError
from app.models.user import User
from app.services.chatbot.conversation_service import ConversationService
from app.services.chatbot.gemini_key_manager import gemini_key_manager
from app.services.chatbot.knowledge_service import KnowledgeService
from app.services.chatbot.output_validator import OutputValidator
from app.services.chatbot.prompt_manager import PromptManager
from app.services.chatbot.providers.provider_manager import ProviderManager
from app.services.chatbot.tool_registry import ToolRegistry
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


def _format_sources(rag_chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sources = []
    for c in rag_chunks:
        pages = c.get("pages", [])
        if isinstance(pages, str):
            try:
                pages = json.loads(pages)
            except Exception:
                pages = []
        sources.append({
            "title": c.get("section_title", ""),
            "section": c.get("section_name", ""),
            "pages": pages,
            "rrf_score": c.get("rrf_score"),
        })
    return sources


# Orchestrates each chatbot turn: conversation, Hybrid RAG, LLM providers, tools, and sanitization.
class ChatbotService:
    # Bind per-request DB session, authenticated user, ConversationService, ProviderManager, KnowledgeService, and ToolRegistry.
    def __init__(
        self,
        db: Session,
        current_user: User,
        provider_manager: ProviderManager | None = None,
    ):
        self.db = db
        self.current_user = current_user
        self.conv_service = ConversationService(db, current_user)
        self.provider_manager = provider_manager or ProviderManager()
        self.knowledge_service = KnowledgeService.get_instance()
        self.tool_registry = ToolRegistry(db, current_user)

    def _prepare_turn(self, conversation_id: int, user_message: str) -> dict[str, Any]:
        t0 = time.monotonic()
        gemini_key_manager.check_user_request(self.current_user.id)

        # ConversationService checks ownership and expiry before refreshing retention.
        conv = self.conv_service.get_conversation(conversation_id)
        if not conv:
            raise ResourceNotFoundError("Conversation not found or has expired.")
        t_ownership = time.monotonic()

        # Filter message text before saving it and using it as a search query.
        safe_msg = OutputValidator.redact_sensitive_info(user_message.strip())

        # Batch touch_activity + auto-title + user message insert into one DB commit.
        self.conv_service.record_user_turn(conv, safe_msg, user_message)
        t_user_persist = time.monotonic()

        # KnowledgeService combines BM25 and pgvector results concurrently for PromptManager.
        retrieval_result = self.knowledge_service.search(query=safe_msg, db=self.db)
        rag_chunks = retrieval_result.get("chunks", [])
        retrieval_mode = retrieval_result.get("retrieval_mode", "unknown")
        retrieval_latency = retrieval_result.get("latency_ms", 0)
        t_rag = time.monotonic()

        # Bind turn-scoped prefetched RAG result so identical tool searches skip re-embedding.
        self.tool_registry._prefetched_query = safe_msg.strip().lower()
        self.tool_registry._prefetched_result = retrieval_result

        # PromptManager labels retrieved passages as reference material before generation.
        rag_context = PromptManager.format_rag_context(rag_chunks, retrieval_mode=retrieval_mode)
        full_system = f"{PromptManager.get_system_instruction()}\n\n{rag_context}"

        # Fetch only the bounded tail of conversation history instead of lazy-loading all rows.
        history_limit = settings.CHATBOT_MAX_HISTORY_MESSAGES or 10
        raw_msgs = self.conv_service.get_recent_messages(conversation_id, limit=history_limit)
        history_payload = [{"role": m.role, "content": m.content} for m in raw_msgs]
        t_history = time.monotonic()

        sources = _format_sources(rag_chunks)
        return {
            "t0": t0,
            "ownership_ms": round((t_ownership - t0) * 1000, 1),
            "user_persist_ms": round((t_user_persist - t_ownership) * 1000, 1),
            "rag_ms": round((t_rag - t_user_persist) * 1000, 1),
            "rag_internal_ms": retrieval_latency,
            "history_ms": round((t_history - t_rag) * 1000, 1),
            "retrieval_mode": retrieval_mode,
            "full_system": full_system,
            "history_payload": history_payload,
            "sources": sources,
        }

    # Build one owned conversation turn, then return sanitized text, retrieval sources and any
    # unsubmitted ticket draft to routes/chatbot.py.
    def process_user_message(self, conversation_id: int, user_message: str) -> dict[str, Any]:
        ctx = self._prepare_turn(conversation_id, user_message)
        t_llm_start = time.monotonic()

        # ProviderManager chooses Gemini or Groq and validates returned tool names.
        response = self.provider_manager.generate_chat_response(
            system_instruction=ctx["full_system"],
            messages=ctx["history_payload"],
            tools_declaration=self.tool_registry.TOOLS_DECLARATION,
        )
        t_llm1 = time.monotonic()

        assistant_text = response.get("text", "")
        tool_calls = response.get("tool_calls", [])
        draft_info = None
        tool_ms = 0.0
        followup_ms = 0.0

        # Two-step tool-calling loop: execute each approved tool via ToolRegistry, capture any
        # ticket draft for the UI, then ask ProviderManager to turn the JSON result into a reply.
        if tool_calls:
            for tc in tool_calls:
                t_name = tc["name"]
                t_args = tc.get("args", {})
                t_tool_start = time.monotonic()
                tool_result = self.tool_registry.execute_tool(t_name, t_args)
                tool_ms += (time.monotonic() - t_tool_start) * 1000

                if t_name == "prepare_ticket_draft" and tool_result.get("status") == "draft_prepared":
                    draft_info = tool_result.get("ticket_draft")

                followup_args = {
                    "system_instruction": ctx["full_system"],
                    "messages": ctx["history_payload"],
                    "tool_name": t_name,
                    "tool_result": tool_result,
                    "tool_args": t_args,
                }
                if response.get("_model_content") is not None:
                    followup_args["model_content"] = response["_model_content"]
                t_fu_start = time.monotonic()
                followup = self.provider_manager.generate_with_tool_result(**followup_args)
                followup_ms += (time.monotonic() - t_fu_start) * 1000
                if followup:
                    assistant_text = followup
                elif not assistant_text and tool_result.get("confirmation_message"):
                    assistant_text = tool_result["confirmation_message"]

        if not assistant_text:
            assistant_text = "I have processed your request. How else may I help with your IT issue?"

        # Filter the reply before ConversationService stores it and the API returns it.
        safe_reply = OutputValidator.sanitize_output(assistant_text)

        t_save_start = time.monotonic()
        tc_json = json.dumps(tool_calls) if tool_calls else None
        saved_msg = self.conv_service.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=safe_reply,
            tool_calls=tc_json,
        )
        persist_ms = round((time.monotonic() - t_save_start) * 1000, 1)
        total_ms = round((time.monotonic() - ctx["t0"]) * 1000, 1)

        logger.info(
            "Chatbot turn stages: user_id=%s mode=%s ownership=%.1fms user_persist=%.1fms "
            "rag=%.1fms history=%.1fms llm1=%.1fms tool=%.1fms llm2=%.1fms persist=%.1fms total=%.1fms",
            self.current_user.id,
            ctx["retrieval_mode"],
            ctx["ownership_ms"],
            ctx["user_persist_ms"],
            ctx["rag_ms"],
            ctx["history_ms"],
            round((t_llm1 - t_llm_start) * 1000, 1),
            round(tool_ms, 1),
            round(followup_ms, 1),
            persist_ms,
            total_ms,
        )

        return {
            "id": saved_msg.id,
            "role": "assistant",
            "content": safe_reply,
            "created_at": saved_msg.created_at.isoformat() if saved_msg.created_at else None,
            "ticket_draft": draft_info,
            "sources": ctx["sources"],
            "retrieval_mode": ctx["retrieval_mode"],
        }

    # Stream one owned conversation turn as SSE events: meta -> token* -> done.
    def stream_user_message(self, conversation_id: int, user_message: str) -> Iterator[tuple[str, dict[str, Any]]]:
        ctx = self._prepare_turn(conversation_id, user_message)
        yield ("meta", {"sources": ctx["sources"], "retrieval_mode": ctx["retrieval_mode"]})

        t_llm_start = time.monotonic()
        ttft_ms: float | None = None
        assistant_text = ""
        tool_calls: list[dict[str, Any]] = []
        model_content: Any = None
        draft_info = None
        tool_ms = 0.0

        for ev in self.provider_manager.stream_chat_response(
            system_instruction=ctx["full_system"],
            messages=ctx["history_payload"],
            tools_declaration=self.tool_registry.TOOLS_DECLARATION,
        ):
            if ev.get("type") == "token":
                chunk = ev.get("text", "")
                if chunk:
                    if ttft_ms is None:
                        ttft_ms = round((time.monotonic() - t_llm_start) * 1000, 1)
                    assistant_text += chunk
                    yield ("token", {"text": chunk})
            elif ev.get("type") == "done":
                assistant_text = ev.get("text", assistant_text)
                tool_calls = ev.get("tool_calls", [])
                model_content = ev.get("_model_content")

        if tool_calls:
            for tc in tool_calls:
                t_name = tc["name"]
                t_args = tc.get("args", {})
                t_tool_start = time.monotonic()
                tool_result = self.tool_registry.execute_tool(t_name, t_args)
                tool_ms += (time.monotonic() - t_tool_start) * 1000

                if t_name == "prepare_ticket_draft" and tool_result.get("status") == "draft_prepared":
                    draft_info = tool_result.get("ticket_draft")

                followup_args = {
                    "system_instruction": ctx["full_system"],
                    "messages": ctx["history_payload"],
                    "tool_name": t_name,
                    "tool_result": tool_result,
                    "tool_args": t_args,
                }
                if model_content is not None:
                    followup_args["model_content"] = model_content

                followup_text = ""
                for ev in self.provider_manager.stream_with_tool_result(**followup_args):
                    if ev.get("type") == "token":
                        chunk = ev.get("text", "")
                        if chunk:
                            if ttft_ms is None:
                                ttft_ms = round((time.monotonic() - t_llm_start) * 1000, 1)
                            followup_text += chunk
                            yield ("token", {"text": chunk})
                    elif ev.get("type") == "done":
                        followup_text = ev.get("text", followup_text)

                if followup_text:
                    assistant_text = followup_text
                elif not assistant_text and tool_result.get("confirmation_message"):
                    assistant_text = tool_result["confirmation_message"]
                    yield ("token", {"text": assistant_text})

        if not assistant_text:
            assistant_text = "I have processed your request. How else may I help with your IT issue?"
            yield ("token", {"text": assistant_text})

        safe_reply = OutputValidator.sanitize_output(assistant_text)
        tc_json = json.dumps(tool_calls) if tool_calls else None
        saved_msg = self.conv_service.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=safe_reply,
            tool_calls=tc_json,
        )

        total_ms = round((time.monotonic() - ctx["t0"]) * 1000, 1)
        logger.info(
            "Chatbot SSE turn: user_id=%s mode=%s ownership=%.1fms user_persist=%.1fms "
            "rag=%.1fms history=%.1fms ttft=%sms tool=%.1fms total=%.1fms",
            self.current_user.id,
            ctx["retrieval_mode"],
            ctx["ownership_ms"],
            ctx["user_persist_ms"],
            ctx["rag_ms"],
            ctx["history_ms"],
            ttft_ms if ttft_ms is not None else "n/a",
            round(tool_ms, 1),
            total_ms,
        )

        yield (
            "done",
            {
                "id": saved_msg.id,
                "role": "assistant",
                "content": safe_reply,
                "created_at": saved_msg.created_at.isoformat() if saved_msg.created_at else None,
                "ticket_draft": draft_info,
                "sources": ctx["sources"],
                "retrieval_mode": ctx["retrieval_mode"],
            },
        )
