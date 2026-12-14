"""Endpointy HTTP aplikacji: /health, /api/token (Web Chat),
/api/messages z uwierzytelnianiem Bot Connector i strona demo."""

import json
import socket
import warnings

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import app as appmod
from config import DefaultConfig


@pytest.fixture
async def make_client():
    clients = []

    async def factory(**overrides):
        client = TestClient(TestServer(appmod.create_app(DefaultConfig(**overrides))))
        await client.start_server()
        clients.append(client)
        return client

    yield factory
    for client in clients:
        await client.close()


async def test_health_reports_local_mode(make_client):
    client = await make_client()
    response = await client.get("/health")
    assert response.status == 200
    assert await response.json() == {"status": "ok", "storage": "memory", "ai": "static", "telemetry": False}


class FakeCosmosContext:
    """Atrapa połączenia z Cosmos DB dla /health: ok, fail (wyjątek) albo slow (brak odpowiedzi)."""

    def __init__(self, mode="ok"):
        self.mode = mode

    async def check(self, timeout_seconds: float) -> bool:
        if self.mode == "slow":
            return False  # CosmosContext.check sam pilnuje limitu czasu
        return self.mode == "ok"

    async def close(self):
        pass


@pytest.fixture
def with_cosmos(monkeypatch):
    def install(mode):
        original = appmod.create_services

        def fake_create_services(config):
            services, _ = original(config)
            return services, FakeCosmosContext(mode)

        monkeypatch.setattr(appmod, "create_services", fake_create_services)

    return install


async def test_health_ok_when_database_answers(make_client, with_cosmos):
    with_cosmos("ok")
    client = await make_client()
    response = await client.get("/health")
    assert response.status == 200
    assert (await response.json())["status"] == "ok" and (await response.json())["storage"] == "cosmos"


@pytest.mark.parametrize("mode", ["fail", "slow"])
async def test_health_returns_503_when_database_unavailable(make_client, with_cosmos, mode):
    """App Service restartuje instancję, która dłużej odpowiada błędem na /health."""
    with_cosmos(mode)
    client = await make_client()
    response = await client.get("/health")
    assert response.status == 503
    assert await response.json() == {"status": "error", "storage": "cosmos", "ai": "static", "telemetry": False}


async def test_token_without_direct_line_secret_returns_503(make_client):
    client = await make_client()
    response = await client.post("/api/token")
    assert response.status == 503


async def test_token_exchanges_secret_server_side(make_client):
    """Atrapa usługi Direct Line: sekret idzie tylko w nagłówku serwer–serwer, przeglądarka dostaje token."""
    seen = {}

    async def generate(request: web.Request):
        seen["auth"] = request.headers.get("Authorization")
        seen["body"] = await request.json()
        return web.json_response({"token": "TOKEN-123", "expires_in": 3600, "conversationId": "c1"})

    fake = web.Application()
    fake.router.add_post("/v3/directline/tokens/generate", generate)
    fake_server = TestServer(fake)
    await fake_server.start_server()
    try:
        client = await make_client(DIRECT_LINE_SECRET="SEKRET", DIRECT_LINE_ENDPOINT=str(fake_server.make_url("")))
        response = await client.post("/api/token")
        data = await response.json()
        expected_domain = str(fake_server.make_url("")).rstrip("/") + "/v3/directline"
    finally:
        await fake_server.close()
    assert response.status == 200
    assert data["token"] == "TOKEN-123" and data["expiresIn"] == 3600
    assert data["userId"].startswith("dl_")
    assert data["domain"] == expected_domain
    assert "SEKRET" not in json.dumps(data)
    assert seen["auth"] == "Bearer SEKRET" and seen["body"] == {"user": {"id": data["userId"]}}


async def test_token_upstream_error_returns_502(make_client):
    async def generate(_):
        return web.json_response({"error": "forbidden"}, status=403)

    fake = web.Application()
    fake.router.add_post("/v3/directline/tokens/generate", generate)
    fake_server = TestServer(fake)
    await fake_server.start_server()
    try:
        client = await make_client(DIRECT_LINE_SECRET="ZLY", DIRECT_LINE_ENDPOINT=str(fake_server.make_url("")))
        response = await client.post("/api/token")
    finally:
        await fake_server.close()
    assert response.status == 502


async def test_token_unreachable_direct_line_returns_502(make_client):
    """Brak połączenia z Direct Line (sieć, DNS, limit czasu) to błąd usługi zewnętrznej (502), a nie 500."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port = probe.getsockname()[1]
    client = await make_client(DIRECT_LINE_SECRET="SEKRET", DIRECT_LINE_ENDPOINT=f"http://127.0.0.1:{free_port}")
    response = await client.post("/api/token")
    assert response.status == 502
    assert "SEKRET" not in await response.text()


def test_create_app_uses_typed_app_keys():
    """Klucze aplikacji aiohttp jako web.AppKey (bez NotAppKeyWarning przy starcie)."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", web.NotAppKeyWarning)
        application = appmod.create_app(DefaultConfig())
    assert application[appmod.SERVICES_KEY].exam.total_questions == 32


def _activity():
    return {
        "type": "message",
        "id": "1",
        "text": "pomoc",
        "channelId": "webchat",
        "serviceUrl": "https://webchat.botframework.com/",
        "from": {"id": "user1"},
        "recipient": {"id": "bot"},
        "conversation": {"id": "conv1"},
    }


async def test_messages_require_bot_connector_token_when_app_id_set(make_client):
    client = await make_client(
        APP_ID="11111111-1111-1111-1111-111111111111",
        APP_TYPE="UserAssignedMSI",
        APP_TENANTID="22222222-2222-2222-2222-222222222222",
    )
    response = await client.post("/api/messages", json=_activity())
    assert response.status == 401
    response = await client.post(
        "/api/messages", json=_activity(), headers={"Authorization": "Bearer nieprawidlowy.token.jwt"}
    )
    assert response.status == 401


async def test_messages_rejects_non_json(make_client):
    client = await make_client()
    response = await client.post("/api/messages", data="to nie json", headers={"Content-Type": "text/plain"})
    assert response.status == 415


async def test_demo_page_is_served(make_client):
    client = await make_client()
    response = await client.get("/")
    assert response.status == 200
    html = await response.text()
    assert "api/token" in html and "botframework-webchat" in html and "webchat/join" in html


@pytest.mark.parametrize(
    ("forwarded", "remote", "expected"),
    [
        ("203.0.113.5:50000", "10.0.0.1", "203.0.113.5"),
        ("[2001:db8::1]:443", "10.0.0.1", "2001:db8::1"),
        ("2001:db8::1", "10.0.0.1", "2001:db8::1"),
        # Klient może dopisać własne wpisy na początku; ostatni dodaje serwer pośredniczący App Service.
        ("1.2.3.4, 203.0.113.5:50000", "10.0.0.1", "203.0.113.5"),
        (None, "127.0.0.1", "127.0.0.1"),
        ("", None, "unknown"),
    ],
)
def test_client_ip(forwarded, remote, expected):
    assert appmod.client_ip(forwarded, remote) == expected


async def test_token_is_rate_limited_per_client_ip(make_client):
    """/api/token jest publiczny, więc jeden adres IP może pobrać ograniczoną liczbę tokenów."""

    async def generate(_):
        return web.json_response({"token": "T", "expires_in": 3600})

    fake = web.Application()
    fake.router.add_post("/v3/directline/tokens/generate", generate)
    fake_server = TestServer(fake)
    await fake_server.start_server()
    try:
        client = await make_client(
            DIRECT_LINE_SECRET="SEKRET",
            DIRECT_LINE_ENDPOINT=str(fake_server.make_url("")),
            TOKEN_LIMIT_PER_HOUR=2,
        )
        first_ip = {"X-Forwarded-For": "203.0.113.5:50000"}
        statuses = [(await client.post("/api/token", headers=first_ip)).status for _ in range(2)]
        limited = await client.post("/api/token", headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.5:50001"})
        other_ip = await client.post("/api/token", headers={"X-Forwarded-For": "198.51.100.7:40000"})
    finally:
        await fake_server.close()
    assert statuses == [200, 200]
    assert limited.status == 429 and int(limited.headers["Retry-After"]) > 0
    assert "error" in await limited.json()
    assert other_ip.status == 200


# --- Polityka prywatności i regulamin (adresy wymagane przy publikacji w Teams i Messengerze) ---


@pytest.mark.parametrize("path, heading", [("/prywatnosc", "Polityka prywatności"), ("/regulamin", "Regulamin")])
async def test_legal_pages_served_as_html(make_client, path, heading):
    client = await make_client()
    response = await client.get(path)
    assert response.status == 200 and response.content_type == "text/html"
    text = await response.text()
    assert f"<h1>{heading}" in text and '<html lang="pl">' in text


async def test_privacy_page_describes_stored_data_and_deletion(make_client):
    client = await make_client()
    text = (await (await client.get("/prywatnosc")).text()).lower()
    for phrase in (
        "pseudonimowy identyfikator",
        "historia odpowiedzi",
        "wyczyść postępy",
        "Azure OpenAI",
        "zgłoszenia błędów",
        "Application Insights",
        "adres IP",
        "/regulamin",
    ):
        assert phrase.lower() in text, phrase


async def test_terms_page_states_educational_use_and_links_privacy(make_client):
    client = await make_client()
    text = await (await client.get("/regulamin")).text()
    for phrase in ("edukacyjny", "nie gwarantuje", "Prawo o ruchu drogowym", "danych osobowych", "/prywatnosc"):
        assert phrase in text, phrase


async def test_demo_page_links_to_legal_pages(make_client):
    client = await make_client()
    text = await (await client.get("/")).text()
    assert 'href="prywatnosc"' in text and 'href="regulamin"' in text
