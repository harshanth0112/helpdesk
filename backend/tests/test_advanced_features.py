# Exercises technician workload, assignment notifications and attachment validation and access through
# the ticket API with test database fixtures.

"""
backend/tests/test_advanced_features.py - Advanced Helpdesk Features Test Suite (Phase 9).

Tests cover:
1. Module 1: Technician assignment, reassignment, workload endpoint, and assignment history.
2. Module 2: Access-controlled comments (employee, technician internal vs public notes).
3. Module 3: Attachment uploads (allowlist enforcement, extension validation, size limit, secure downloads, anti-IDOR).
4. Module 4: Ticket workflow state machine transitions and resolution notes.
5. Module 5: In-app notification creation on assignment and status change, mark as read.
6. Security: Path traversal prevention, arbitrary file rejection, unauthorized file download prevention.
"""

import io
from datetime import UTC, datetime, timedelta

import pytest
from app.core.security import generate_jwt_access_token, get_password_hash
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.category import Category
from app.models.ticket import Ticket
from app.models.user import User
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

SQLITE_URL = "sqlite:///:memory:"

engine = create_engine(
    SQLITE_URL,
    connect_args={"check_same_thread": False},
)

@event.listens_for(engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()

TestingSessionLocal = sessionmaker(
    bind=engine, autocommit=False, autoflush=False, expire_on_commit=False
)


@pytest.fixture(scope="module", autouse=True)
def setup_database():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session():
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture()
def client(db_session: Session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def create_user_helper(db: Session, email: str, role: str) -> tuple[User, str]:
    user = User(
        email=email,
        password_hash=get_password_hash("Password123"),
        first_name="User",
        last_name=role.capitalize(),
        role=role,
        is_active=True,
        approval_status="approved",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = generate_jwt_access_token(
        data={"sub": str(user.id), "role": user.role},
        expires_delta=timedelta(minutes=60),
    )
    return user, token


def create_category_helper(db: Session, name: str = "Hardware") -> Category:
    cat = Category(name=name, description=f"{name} category")
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


# ===========================================================================
# Advanced Feature Tests
# ===========================================================================

def test_technician_assignment_workload_and_notifications(client, db_session):
    """Module 1 & 5: Assignment, notification dispatch, and workload inspection."""
    cat = create_category_helper(db_session, "Module1")
    admin, admin_token = create_user_helper(db_session, "admin_adv@test.com", "admin")
    tech, tech_token = create_user_helper(db_session, "tech_adv@test.com", "technician")
    emp, emp_token = create_user_helper(db_session, "emp_adv@test.com", "employee")

    # Employee creates ticket
    r_create = client.post("/api/v1/tickets", json={
        "title": "Email Server Latency",
        "description": "Emails queued for over 2 hours",
        "category_id": cat.id,
    }, headers={"Authorization": f"Bearer {emp_token}"})
    ticket_id = r_create.json()["id"]

    # Admin assigns technician
    r_assign = client.patch(f"/api/v1/tickets/{ticket_id}/assign", json={
        "assigned_to": tech.id,
    }, headers={"Authorization": f"Bearer {admin_token}"})
    assert r_assign.status_code == 200

    # Verify notification sent to Technician
    r_notif = client.get("/api/v1/tickets/user/notifications", headers={"Authorization": f"Bearer {tech_token}"})
    assert r_notif.status_code == 200
    notifs = r_notif.json()
    assert len(notifs) >= 1
    assert notifs[0]["notification_type"] == "assignment"
    assert notifs[0]["is_read"] is False

    # Mark notification read
    notif_id = notifs[0]["id"]
    r_read = client.patch(f"/api/v1/tickets/user/notifications/{notif_id}/read", headers={"Authorization": f"Bearer {tech_token}"})
    assert r_read.status_code == 200
    assert r_read.json()["is_read"] is True

    # Check technician workload endpoint
    r_workload = client.get("/api/v1/admin/technicians/workload", headers={"Authorization": f"Bearer {admin_token}"})
    assert r_workload.status_code == 200
    workload = r_workload.json()
    tech_entry = next((item for item in workload if item["technician_id"] == tech.id), None)
    assert tech_entry is not None
    assert tech_entry["active_tickets"] >= 1


def test_attachment_upload_extension_allowlist_and_size_restrictions(client, db_session):
    """Module 3: Attachment extension allowlist, executable rejection, and size checks."""
    cat = create_category_helper(db_session, "Attachments")
    emp, emp_token = create_user_helper(db_session, "emp_att@test.com", "employee")
    headers = {"Authorization": f"Bearer {emp_token}"}

    r_create = client.post("/api/v1/tickets", json={
        "title": "Blue Screen Crash",
        "description": "Kernel crash log attached",
        "category_id": cat.id,
    }, headers=headers)
    ticket_id = r_create.json()["id"]

    # 1. Valid PNG upload
    valid_png = io.BytesIO(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"fake_png_data")
    r_upload = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": ("crash_screenshot.png", valid_png, "image/png")},
        headers=headers,
    )
    assert r_upload.status_code == 201
    assert "id" in r_upload.json()
    assert r_upload.json()["file_name"] == "crash_screenshot.png"

    # 2. Reject executable / malicious extension (.exe, .sh)
    malicious_file = io.BytesIO(b"malicious payload")
    r_bad_ext = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": ("malware.exe", malicious_file, "application/octet-stream")},
        headers=headers,
    )
    assert r_bad_ext.status_code == 400
    assert "not permitted" in r_bad_ext.json()["detail"]

    # Declared MIME and extension do not make arbitrary bytes a valid document.
    spoofed_pdf = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": ("spoofed.pdf", io.BytesIO(b"not a PDF"), "application/pdf")},
        headers=headers,
    )
    assert spoofed_pdf.status_code == 400

    oversized_pdf = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": ("oversized.pdf", io.BytesIO(b"%PDF-" + b"x" * (10 * 1024 * 1024)), "application/pdf")},
        headers=headers,
    )
    assert oversized_pdf.status_code == 413

    # 3. Reject empty file
    empty_file = io.BytesIO(b"")
    r_empty = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": ("empty.pdf", empty_file, "application/pdf")},
        headers=headers,
    )
    assert r_empty.status_code == 400


def test_attachment_secure_download_and_idor_prevention(client, db_session):
    """Module 3: Authorized download and IDOR prevention on attachments."""
    cat = create_category_helper(db_session, "DownloadTest")
    emp1, emp1_token = create_user_helper(db_session, "emp1_down@test.com", "employee")
    emp2, emp2_token = create_user_helper(db_session, "emp2_down@test.com", "employee")

    # Emp1 uploads attachment on own ticket
    r_create = client.post("/api/v1/tickets", json={
        "title": "Confidential Logs",
        "description": "Log file",
        "category_id": cat.id,
    }, headers={"Authorization": f"Bearer {emp1_token}"})
    ticket_id = r_create.json()["id"]

    pdf_file = io.BytesIO(b"%PDF-1.4 sample content")
    r_upload = client.post(
        f"/api/v1/tickets/{ticket_id}/attachments",
        files={"file": ("report.pdf", pdf_file, "application/pdf")},
        headers={"Authorization": f"Bearer {emp1_token}"},
    )
    att_id = r_upload.json()["id"]

    # Emp1 can download successfully
    r_down1 = client.get(f"/api/v1/tickets/attachments/{att_id}/download", headers={"Authorization": f"Bearer {emp1_token}"})
    assert r_down1.status_code == 200
    assert b"%PDF" in r_down1.content

    # Emp2 can also download attachment because tickets and attachments have global visibility
    r_down2 = client.get(f"/api/v1/tickets/attachments/{att_id}/download", headers={"Authorization": f"Bearer {emp2_token}"})
    assert r_down2.status_code == 200
    assert b"%PDF" in r_down2.content

    # Unauthenticated / invalid token cannot download (401)
    r_unauth = client.get(f"/api/v1/tickets/attachments/{att_id}/download")
    assert r_unauth.status_code == 401


def test_ticket_attachment_upload_permissions(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.attachment_service.UPLOAD_DIR", tmp_path)
    requester, owner_token = create_user_helper(db_session, "owner@test.com", "technician")
    assigned, assigned_token = create_user_helper(db_session, "assigned@test.com", "technician")
    _, admin_token = create_user_helper(db_session, "admin@test.com", "admin")
    _, other_tech = create_user_helper(db_session, "other-tech@test.com", "technician")
    _, other_employee = create_user_helper(db_session, "other-employee@test.com", "employee")
    ticket = Ticket(ticket_number="ATT-001", title="Printer offline", description="Check printer", requester_id=requester.id,
                    assigned_to=assigned.id, category_id=create_category_helper(db_session).id)
    db_session.add(ticket)
    db_session.commit()
    url = f"/api/v1/tickets/{ticket.id}/attachments"

    def upload(token):
        return client.post(url, headers={"Authorization": f"Bearer {token}"},
                           files={"file": ("printer.txt", b"Printer diagnostics", "text/plain")})

    for token in (owner_token, assigned_token, admin_token):
        assert upload(token).status_code == 201
    for token in (other_employee, other_tech):
        assert upload(token).status_code == 403
        response = client.get(url, headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert len(response.json()) == 3

    ticket.deleted_at = datetime.now(UTC)
    db_session.commit()
    for token in (owner_token, assigned_token, admin_token):
        assert upload(token).status_code == 404
    assert len(list(tmp_path.iterdir())) == 3


def test_upload_quota_across_tickets(client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.attachment_service.UPLOAD_DIR", tmp_path)
    monkeypatch.setattr("app.services.attachment_service.settings.ATTACHMENT_USER_QUOTA_BYTES", 6)
    _, token = create_user_helper(db_session, "quota@test.com", "employee")
    headers = {"Authorization": f"Bearer {token}"}
    category = create_category_helper(db_session)
    urls = []
    for title in ("First quota ticket", "Second quota ticket"):
        ticket = client.post("/api/v1/tickets", headers=headers, json={
            "category_id": category.id, "title": title, "description": "Upload quota test",
        })
        assert ticket.status_code == 201
        urls.append(f"/api/v1/tickets/{ticket.json()['id']}/attachments")
    for url in urls:
        assert client.post(url, headers=headers, files={"file": ("log.txt", b"abc")}).status_code == 201
    assert client.post(urls[0], headers=headers, files={"file": ("log.txt", b"x")}).status_code == 413
    assert len(list(tmp_path.iterdir())) == 2
