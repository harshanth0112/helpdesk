# Validates uploaded bytes and maps them to disk files plus ticket attachment rows. The ticket routes
# use the same service to resolve authenticated downloads.

"""
app/services/attachment_service.py - Secure File Upload & Download Service.

Security Rules:
- Enforce strict file extension allowlist for supported image, document, and log files.
- Enforce MIME type verification
- Enforce file size limit (max 10MB per file)
- Sanitize original filename (remove directory traversal characters like ../, ..\\)
- Generate cryptographically secure random UUID server-side storage filename
- Verify user has ticket access before downloading
- Prevent executable extensions (.exe, .sh, .bat, .js, .py, .php, etc.)
"""

import io
import os
import uuid
import zipfile
from pathlib import Path

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.core.exceptions import PermissionDeniedError, ResourceNotFoundError
from app.core.permissions import check_ticket_access
from app.models.attachment import Attachment
from app.models.ticket import Ticket
from app.models.user import User
from app.services.ticket_service import log_audit

UPLOAD_DIR = Path("uploads/tickets").resolve()
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".pdf", ".txt", ".log", ".docx", ".xlsx"}

ALLOWED_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "application/pdf",
    "text/plain",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}

MIME_TYPE_BY_EXTENSION = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


# Strip directory components and traversal sequences from an uploaded filename.
def sanitize_filename(filename: str) -> str:
    """Strip path traversal components."""
    # Remove folder paths (../, /, \) so attackers cannot write outside uploads/tickets/
    clean = os.path.basename(filename)
    clean = clean.replace("..", "").replace("/", "").replace("\\", "").strip()
    return clean or "unnamed_attachment"


# Inspect magic bytes or ZIP structure to verify file contents match the allowed extension.
def _validate_file_content(ext: str, content: bytes) -> str:
    """Check a file's bytes against its permitted extension and return canonical MIME."""
    # Verify actual file magic bytes/structure so renamed executables (e.g. .exe -> .png) are rejected
    mime_type = MIME_TYPE_BY_EXTENSION.get(ext)
    valid = False

    if ext == ".png":
        # PNG files must start with the 8-byte PNG signature and have an IHDR header
        valid = (
            content.startswith(b"\x89PNG\r\n\x1a\n")
            and len(content) >= 24
            and content[12:16] == b"IHDR"
        )
    elif ext in {".jpg", ".jpeg"}:
        # JPEG files must start with FF D8 FF magic bytes
        valid = content.startswith(b"\xff\xd8\xff")
    elif ext == ".pdf":
        # PDF files must start with %PDF-
        valid = content.startswith(b"%PDF-")
    elif ext in {".txt", ".log"}:
        # Text/log files must be valid UTF-8 with no null bytes
        try:
            content.decode("utf-8")
            valid = b"\x00" not in content
        except UnicodeDecodeError:
            valid = False
    elif ext in {".docx", ".xlsx"}:
        # Office files are ZIP archives that must contain [Content_Types].xml and their main XML
        required_member = "word/document.xml" if ext == ".docx" else "xl/workbook.xml"
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                names = set(archive.namelist())
                valid = "[Content_Types].xml" in names and required_member in names
        except (OSError, zipfile.BadZipFile):
            valid = False

    if not valid or mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File content does not match an allowed file type.",
        )

    return mime_type


# Validate upload size/type, write bytes to a UUID filename on disk, and record Attachment + audit rows.
async def save_attachment(
    db: Session,
    ticket_id: int,
    file: UploadFile,
    user: User,
) -> Attachment:
    # Serialize the permission decision with reassignment and soft deletion.
    ticket = db.get(Ticket, ticket_id, with_for_update=True, populate_existing=True)
    if not ticket or ticket.deleted_at is not None:
        raise ResourceNotFoundError("Ticket not found.")

    check_ticket_access(user, ticket)

    assigned_technician = user.role == "technician" and ticket.assigned_to == user.id
    if ticket.requester_id != user.id and user.role != "admin" and not assigned_technician:
        raise PermissionDeniedError("Only the requester, assigned technician, or admin can upload attachments.")

    original_name = sanitize_filename(file.filename or "file")
    ext = Path(original_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File extension '{ext}' is not permitted. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    # Read in bounded chunks so oversized uploads are rejected before the full
    # request is copied into application memory.
    chunks = []
    file_size = 0
    while chunk := await file.read(64 * 1024):
        file_size += len(chunk)
        if file_size > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="File size exceeds the 10MB limit.",
            )
        chunks.append(chunk)

    if file_size == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot upload an empty file.",
        )

    content = b"".join(chunks)

    # Do not trust the MIME type supplied by the multipart client.
    mime_type = _validate_file_content(ext, content)

    # Serialize uploads across this account's tickets. Soft-deleted files still occupy disk.
    db.get(User, user.id, with_for_update=True)
    stored = db.query(func.sum(Attachment.file_size_bytes)).filter_by(uploaded_by=user.id).scalar() or 0
    if stored + file_size > settings.ATTACHMENT_USER_QUOTA_BYTES:
        raise HTTPException(status_code=413, detail="Attachment storage quota exceeded.")

    # 4. Generate random server-side filename to prevent file execution or overwrite
    random_filename = f"{uuid.uuid4().hex}{ext}"
    destination_path = UPLOAD_DIR / random_filename

    with open(destination_path, "wb") as f:
        f.write(content)

    attachment = Attachment(
        ticket_id=ticket.id,
        uploaded_by=user.id,
        file_name=original_name,
        file_path=str(destination_path),
        file_size_bytes=file_size,
        mime_type=mime_type,
    )
    db.add(attachment)

    log_audit(
        db,
        ticket_id=ticket.id,
        actor_id=user.id,
        action="attachment_uploaded",
        new_values={"file_name": original_name, "file_size": file_size},
    )
    db.commit()
    db.refresh(attachment)
    return attachment


# Verify ticket access and path-traversal safety before returning an Attachment and disk Path.
def get_attachment_for_download(
    db: Session,
    attachment_id: int,
    user: User,
) -> tuple[Attachment, Path]:
    attachment = db.get(Attachment, attachment_id)
    if not attachment or attachment.deleted_at is not None:
        raise ResourceNotFoundError("Attachment not found.")

    ticket = db.get(Ticket, attachment.ticket_id)
    if not ticket or ticket.deleted_at is not None:
        raise ResourceNotFoundError("Associated ticket not found.")

    check_ticket_access(user, ticket)

    file_path = Path(attachment.file_path).resolve()

    # Path traversal safety check: ensure path is strictly within UPLOAD_DIR
    if not file_path.is_relative_to(UPLOAD_DIR) or not file_path.exists():
        raise ResourceNotFoundError("File not found on server storage.")

    return attachment, file_path
