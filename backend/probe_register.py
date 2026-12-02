import uuid

from app.main import app
from fastapi.testclient import TestClient

# Step 1: Create an in-memory FastAPI test client (no real server needed)
c = TestClient(app, raise_server_exceptions=True)

# Step 2: Build a unique fake registration payload using a random UUID
payload = {
    "email": f"probe_{uuid.uuid4().hex[:8]}@example.com",
    "password": "Passw0rd123",
    "first_name": "Probe",
    "last_name": "User",
}

# Step 3: Send POST /api/v1/auth/register and print the HTTP status + response body
r = c.post("/api/v1/auth/register", json=payload)
print("STATUS", r.status_code)
print(r.text[:2000])
