# Maintenance entry point for purging expired conversations. The job wrapper supplies a database
# session and the service reports how many conversations it removed.

import logging
from datetime import UTC, datetime

from app.db.session import SessionLocal
from app.models.chat import ChatConversation
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)


# Scheduled maintenance service that purges expired ChatConversation rows.
class CleanupService:
    """
    Handles automatic deletion of inactive chat conversations after 7 days (or configured retention days).
    Enforces atomic database transactions and prevents deletion of any unrelated data
    (such as tickets, ticket comments, users, or attachments).
    """

    # Delete all conversations whose expires_at <= now in a single transaction.
    @classmethod
    def cleanup_expired_conversations(cls, db: Session) -> int:
        now = datetime.now(UTC)
        try:
            # Query IDs of expired conversations
            expired_convs = db.execute(
                select(ChatConversation.id).where(ChatConversation.expires_at <= now)
            ).scalars().all()

            if not expired_convs:
                return 0

            # Delete in an atomic transaction
            deleted_count = len(expired_convs)
            db.execute(
                delete(ChatConversation).where(ChatConversation.id.in_(expired_convs))
            )
            db.commit()
            logger.info(f"Chatbot Cleanup: Successfully purged {deleted_count} expired chat conversation(s).")
            return deleted_count

        except Exception as e:
            db.rollback()
            logger.error(f"Chatbot Cleanup failed: {e}", exc_info=True)
            raise

    # CLI/cron entrypoint opening a SessionLocal, running cleanup, and closing the session.
    @classmethod
    def run_cleanup_job(cls):
        """
        Entrypoint for external cron jobs or scheduled workers.
        """
        db: Session = SessionLocal()
        try:
            purged = cls.cleanup_expired_conversations(db)
            print(f"[Chatbot Cleanup Job] Purged {purged} expired conversations at {datetime.now(UTC)}")
        finally:
            db.close()


if __name__ == "__main__":
    CleanupService.run_cleanup_job()
