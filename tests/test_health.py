"""Health, security headers, error handling, and i18n persistence tests."""


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["status"] == "ok"
    assert data["stations"] >= 450


def test_security_headers(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert resp.headers.get("X-Content-Type-Options") == "nosniff"
    assert resp.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert resp.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_404_json_and_html(client):
    api_resp = client.get("/api/does-not-exist")
    assert api_resp.status_code == 404
    assert api_resp.get_json()["error"] == "Resource not found"

    html_resp = client.get("/no-such-page")
    assert html_resp.status_code == 404
    assert b"404" in html_resp.data


def test_locale_persists_in_session(client):
    resp = client.get("/?lang=es")
    assert resp.status_code == 200
    assert "Planifica un Viaje Confiable".encode("utf-8") in resp.data

    # Navigating to another page without ?lang= should stay in Spanish
    resp2 = client.get("/dashboard")
    assert resp2.status_code == 200
    assert "Estado del Metro de NYC en Vivo".encode("utf-8") in resp2.data

    # Switching back to English works
    resp3 = client.get("/?lang=en")
    assert resp3.status_code == 200
    assert b"Plan a Reliable NYC Subway Trip" in resp3.data
