"""Synthetic login helpers. Never used by the application."""
TEST_USERNAME = "fixture-owner"
TEST_PASSWORD = "fixture passphrase 2026"


def open_session(client):
    state = client.get("/api/session").json()
    headers = {"X-Local-Request":state["token"]}
    route = "setup" if state["setup_required"] else "unlock"
    result = client.post("/api/login/" + route, headers=headers,
                         json={"username":TEST_USERNAME,"password":TEST_PASSWORD})
    assert result.status_code == 200, result.text
    return headers


def unlock_browser(page, expect, *, setup=False):
    page.locator("#login-user").fill(TEST_USERNAME)
    page.locator("#login-password").fill(TEST_PASSWORD)
    if setup:
        expect(page.locator("#login-confirm")).to_be_visible()
        page.locator("#login-confirm").fill(TEST_PASSWORD)
    page.locator("#login-submit").click()
    expect(page.locator("#lock-workspace")).to_be_visible()
