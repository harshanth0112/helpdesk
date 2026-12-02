# Orchestrates a live turn for routes/chatbot.py. Owned database state, hybrid search, prompt assembly,
# provider failover, scoped tools and output filtering converge in the reply returned to the browser.

"""
chatbot_service.py — End-to-end chatbot orchestration using Hybrid RAG.

Pipeline per user message:
  1. Validate conversation ownership + expiry
  2. Touch last_activity_at / reset 7-day retention window
  3. Auto-title conversation from first message
  4. Redact sensitive credentials from user input
  5. Persist user message
  6. Run Hybrid RAG: BM25 + pgvector (via knowledge_service.search())
  7. Format bounded system instruction + RRF-fused reference context
  8. Query Gemini with approved tool registry declarations
  9. Dispatch approved tools (strict allowlist, Pydantic-validated args)
  10. Follow-up with Gemini on tool results to get a natural response
  11. Sanitize model output (strip XSS, scripts, raw HTML)
  12. Persist assistant message
  13. Return response with ticket_draft and source citations
"""
import json
import logging
from typing import Any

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

    # Build one owned conversation turn, then return sanitized text, retrieval sources and any
    # unsubmitted ticket draft to routes/chatbot.py.
    def process_user_message(self, conversation_id: int, user_message: str) -> dict[str, Any]:
        gemini_key_manager.check_user_request(self.current_user.id)

        # ConversationService checks ownership and expiry before refreshing retention.
        conv = self.conv_service.get_conversation(conversation_id)
        if not conv:
            raise ResourceNotFoundError("Conversation not found or has expired.")

        self.conv_service.touch_activity(conv)

        if conv.title == "New Conversation" and user_message.strip():
            clean_title = user_message.strip()[:40]
            if len(user_message.strip()) > 40:
                clean_title += "..."
            conv.title = clean_title
            self.db.commit()

        # Filter message text before saving it and using it as a search query.
        safe_msg = OutputValidator.redact_sensitive_info(user_message.strip())

        self.conv_service.add_message(conversation_id, role="user", content=safe_msg)

        # KnowledgeService combines BM25 and pgvector results for PromptManager.
        retrieval_result = self.knowledge_service.search(query=safe_msg, db=self.db)
        rag_chunks       = retrieval_result.get("chunks", [])
        retrieval_mode   = retrieval_result.get("retrieval_mode", "unknown")
        retrieval_latency = retrieval_result.get("latency_ms", 0)
        logger.info(
            f"Hybrid RAG: mode={retrieval_mode}, "
            f"chunks={len(rag_chunks)}, latency={retrieval_latency}ms, "
            f"user_id={self.current_user.id}"
        )

        # PromptManager labels retrieved passages as reference material before generation.
        rag_context = PromptManager.format_rag_context(rag_chunks, retrieval_mode=retrieval_mode)
        full_system = f"{PromptManager.get_system_instruction()}\n\n{rag_context}"

        # Limit how much prior conversation the provider receives on each turn.
        history_limit = settings.CHATBOT_MAX_HISTORY_MESSAGES or 10
        raw_msgs = conv.messages[-history_limit:]
        history_payload = [{"role": m.role, "content": m.content} for m in raw_msgs]

        # ProviderManager chooses Gemini or Groq and validates returned tool names.
        response = self.provider_manager.generate_chat_response(
            system_instruction=full_system,
            messages=history_payload,
            tools_declaration=self.tool_registry.TOOLS_DECLARATION,
        )

        assistant_text = response.get("text", "")
        tool_calls     = response.get("tool_calls", [])
        draft_info     = None

        # Two-step tool-calling loop: execute each approved tool via ToolRegistry, capture any
        # ticket draft for the UI, then ask ProviderManager to turn the JSON result into a reply.
        if tool_calls:
            for tc in tool_calls:
                t_name = tc["name"]
                t_args = tc.get("args", {})
                # ToolRegistry validates arguments and runs the tool as the current user.
                tool_result = self.tool_registry.execute_tool(t_name, t_args)

                if t_name == "prepare_ticket_draft" and tool_result.get("status") == "draft_prepared":
                    draft_info = tool_result.get("ticket_draft")

                followup_args = {
                    "system_instruction": full_system,
                    "messages": history_payload,
                    "tool_name": t_name,
                    "tool_result": tool_result,
                    "tool_args": t_args,
                }
                # Preserve Gemini model content so a signed tool call can be continued.
                if response.get("_model_content") is not None:
                    followup_args["model_content"] = response["_model_content"]
                followup = self.provider_manager.generate_with_tool_result(
                    **followup_args
                )
                if followup:
                    assistant_text = followup
                elif not assistant_text and tool_result.get("confirmation_message"):
                    assistant_text = tool_result["confirmation_message"]

        if not assistant_text:
            assistant_text = "I have processed your request. How else may I help with your IT issue?"

        # Filter the reply before ConversationService stores it and the API returns it.
        safe_reply = OutputValidator.sanitize_output(assistant_text)

        tc_json = json.dumps(tool_calls) if tool_calls else None
        saved_msg = self.conv_service.add_message(
            conversation_id=conversation_id,
            role="assistant",
            content=safe_reply,
            tool_calls=tc_json,
        )

        # Cite the initial search passages. Tool searches can return different matches.
        sources = []
        for c in rag_chunks:
            pages = c.get("pages", [])
            if isinstance(pages, str):
                try:
                    pages = json.loads(pages)
                except Exception:
                    pages = []
            sources.append({
                "title":   c.get("section_title", ""),
                "section": c.get("section_name", ""),
                "pages":   pages,
                "rrf_score": c.get("rrf_score"),
            })

        return {
            "id":           saved_msg.id,
            "role":         "assistant",
            "content":      safe_reply,
            "created_at":   saved_msg.created_at.isoformat() if saved_msg.created_at else None,
            "ticket_draft": draft_info,
            "sources":      sources,
            "retrieval_mode": retrieval_mode,
        }
