import os
import uuid
import pytest
import requests
import time
import hashlib

# Configuration - adjust to your local dev environment
API_BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8002/api/v1")
AUTH_URL = os.getenv("AUTH_URL", "http://localhost:8001/api/v1/auth")

@pytest.fixture
def auth_token():
    # Attempt to sign up/login as a test user
    test_user = {
        "email": f"test_ai_{uuid.uuid4().hex[:6]}@example.com",
        "password": "TestPassword123!",
        "org_name": "TestAIOrg"
    }
    # Signup
    try:
        requests.post(f"{AUTH_URL}/signup", json=test_user)
    except:
        pass
        
    # Login
    resp = requests.post(f"{AUTH_URL}/login", data={
        "username": test_user["email"],
        "password": test_user["password"]
    })
    resp.raise_for_status()
    return resp.json()["access_token"]

def test_e2e_ai_pipeline(auth_token):
    headers = {"Authorization": f"Bearer {auth_token}"}
    
    # 1. Initiate Upload
    filename = "test_card.jpg"
    # Create a dummy image file for testing
    with open(filename, "wb") as f:
        f.write(os.urandom(1024 * 1024)) # 1MB dummy data
        
    with open(filename, "rb") as f:
        file_data = f.read()
        expected_checksum = hashlib.sha256(file_data).hexdigest()

    init_resp = requests.post(
        f"{API_BASE_URL}/uploads/initiate",
        headers=headers,
        json={"filename": filename, "content_type": "image/jpeg", "file_size": len(file_data)}
    )
    init_resp.raise_for_status()
    upload_data = init_resp.json()
    assert "upload_id" in upload_data
    assert len(upload_data["parts"]) > 0
    
    upload_id = upload_data["upload_id"]
    object_key = upload_data["object_key"]
    part1_url = upload_data["parts"][0]["presigned_url"]

    # 2. Upload Part
    put_resp = requests.put(part1_url, data=file_data)
    put_resp.raise_for_status()
    etag = put_resp.headers["ETag"].strip('"')

    # 3. Complete Upload
    complete_resp = requests.post(
        f"{API_BASE_URL}/uploads/complete",
        headers=headers,
        json={
            "upload_id": upload_id,
            "object_key": object_key,
            "parts": [{"part_number": 1, "etag": etag}],
            "expected_checksum": expected_checksum
        }
    )
    complete_resp.raise_for_status()
    scan_data = complete_resp.json()
    scan_id = scan_data["id"]
    assert scan_data["status"] in ["uploaded", "queued", "preprocessing", "completed"]

    # 4. Wait for Rule-Based Processing
    # (In a real environment, scan-worker handles this)
    max_wait = 30
    start_time = time.time()
    while time.time() - start_time < max_wait:
        resp = requests.get(f"{API_BASE_URL}/scans/{scan_id}", headers=headers)
        if resp.json()["status"] == "completed":
            break
        time.sleep(2)
    
    # 5. Trigger AI Inference
    infer_resp = requests.post(f"{API_BASE_URL}/scans/{scan_id}/infer", headers=headers)
    infer_resp.raise_for_status()
    
    # 6. Wait for AI Completion
    start_time = time.time()
    while time.time() - start_time < max_wait:
        resp = requests.get(f"{API_BASE_URL}/scans/{scan_id}", headers=headers)
        status = resp.json()["status"]
        if status == "ai_completed":
            break
        if status == "ai_failed":
            pytest.fail("AI Inference failed according to DB status")
        time.sleep(2)
    
    # 7. Verify AI Detections
    det_resp = requests.get(f"{API_BASE_URL}/scans/{scan_id}/detections", headers=headers)
    det_resp.raise_for_status()
    detections = det_resp.json()
    assert isinstance(detections, list)
    
    # 8. Verify Hybrid Grade
    grading_resp = requests.get(f"{API_BASE_URL}/scans/{scan_id}/grading", headers=headers)
    grading_resp.raise_for_status()
    grading = grading_resp.json()
    assert grading["is_ai_graded"] is True
    assert "weights_json" in grading
    
    # 9. Cleanup
    if os.path.exists(filename):
        os.remove(filename)
    print(f"E2E Test Passed for Scan {scan_id}")
