from fastapi import status


def test_api_not_found_returns_standard_error(client):
    """Verify that a 404 returns the AGS standard error structure."""
    response = client.get("/api/v1/non-existent-endpoint")
    assert response.status_code == status.HTTP_404_NOT_FOUND

    data = response.json()
    assert "error" in data
    assert "message" in data
    assert data["error"] == "not_found"


def test_api_internal_error_is_sanitized(client, mocker):
    """Verify that unhandled exceptions are masked and don't leak stack traces."""
    # Mock where TenantRepository is used in cards route
    mocker.patch(
        "app.api.v1.routes.cards.TenantRepository.get_by_id",
        side_effect=Exception("Database connection timeout - secret_key=12345"),
    )

    # We need a valid token to reach the route
    headers = {"Authorization": "Bearer fake-token"}
    # Use a real endpoint but trigger the patched repo
    response = client.get("/api/v1/cards/00000000-0000-0000-0000-000000000000", headers=headers)

    assert response.status_code == status.HTTP_500_INTERNAL_SERVER_ERROR
    data = response.json()
    assert "error" in data
    assert "An unexpected error occurred" in data["message"]
    assert "secret_key" not in data["message"], "Sensitive info leaked!"
    assert data["error"] == "internal_server_error"
