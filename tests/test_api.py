import asyncio

from httpx import ASGITransport, AsyncClient

from repocheck.api import app, scan_slots


def request(method, path, **kwargs):
    async def send():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            return await client.request(method, path, **kwargs)

    return asyncio.run(send())


def test_health_and_openapi():
    assert request("GET", "/health").json() == {"status": "ok"}
    assert request("GET", "/docs").status_code == 200
    specification = request("GET", "/openapi.json").json()
    assert set(specification["paths"]["/api/v1/scans"]["post"]["responses"]) >= {"200", "422", "429", "502"}


def test_scan_response_uses_commit_and_does_not_echo_secrets(local_repository, fake_values):
    response = request("POST", "/api/v1/scans", json={"url": "https://github.com/example/project.git"})
    assert response.status_code == 200
    assert response.json()["commit_sha"] == local_repository[1]
    assert response.json()["status"] == "partial"
    assert all(secret not in response.text for secret in fake_values.values())


def test_invalid_input_is_never_echoed(fake_values):
    secret = fake_values["sk"]
    malformed = request("POST", "/api/v1/scans", content=f'{{"url":"{secret}"', headers={"Content-Type": "application/json"})
    wrong_type = request("POST", "/api/v1/scans", json={"url": {"secret": secret}})
    invalid_url = request("POST", "/api/v1/scans", json={"url": f"https://{secret}@github.com/example/project"})
    empty = request("POST", "/api/v1/scans", json={})
    for response in (malformed, wrong_type, invalid_url, empty):
        assert response.status_code == 422
        assert response.json()["status"] == "failed"
        assert secret not in response.text
    assert invalid_url.json()["error"]["code"] == "invalid_repository_url"


def test_capacity_error_does_not_block():
    acquired = 0
    while scan_slots.acquire(blocking=False):
        acquired += 1
    try:
        response = request("POST", "/api/v1/scans", json={"url": "https://github.com/example/project"})
        assert response.status_code == 429 and response.headers["Retry-After"] == "5"
        assert response.json()["error"]["code"] == "scan_slots_busy"
    finally:
        for _ in range(acquired):
            scan_slots.release()
