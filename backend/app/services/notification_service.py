# Ticket services create these notifications. The ticket router reads them for the signed-in user.

"""
app/services/notification_service.py - In-app Notification Dispatch and Management.
"""

from sqlalchemy.orm import Session

from app.models.notification import Notification


# Insert and commit an unread in-app Notification row for a user and ticket.
def create_notification(
    db: Session,
    user_id: int,
    ticket_id: int,
    title: str,
    message: str,
    notification_type: str,
    *,
    commit: bool = True,
) -> Notification:
    notif = Notification(
        user_id=user_id,
        ticket_id=ticket_id,
        title=title,
        message=message,
        notification_type=notification_type,
        is_read=False,
    )
    # Commit on the caller session, including any pending ticket writes.
    db.add(notif)
    if commit:
        db.commit()
        db.refresh(notif)
    return notif


# Return up to 50 recent notifications for a user, optionally filtered to unread items.
def get_user_notifications(db: Session, user_id: int, unread_only: bool = False) -> list[Notification]:
    query = db.query(Notification).filter(Notification.user_id == user_id)
    if unread_only:
        query = query.filter(Notification.is_read.is_(False))
    return query.order_by(Notification.created_at.desc()).limit(50).all()


# Mark a notification as read only if it belongs to the requesting user.
def mark_notification_as_read(db: Session, notification_id: int, user_id: int) -> Notification | None:
    notif = db.get(Notification, notification_id)
    # Require the recipient to match before writing read status.
    if notif and notif.user_id == user_id:
        notif.is_read = True
        db.commit()
        db.refresh(notif)
    return notif
