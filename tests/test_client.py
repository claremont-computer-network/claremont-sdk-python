import pytest

from claremont import Claremont
from claremont.client import AuthError


def test_bearer_token_header():
    client = Claremont(bearer_token="jwt-token")
    assert client._auth_headers() == {"Authorization": "Bearer jwt-token"}


def test_api_key_header():
    client = Claremont(api_key="cws_key")
    assert client._auth_headers() == {"X-Api-Key": "cws_key"}


def test_email_alone_cannot_authenticate():
    client = Claremont(email="user@example.com")
    with pytest.raises(AuthError):
        client.authenticate()


def test_api_key_authentication_checks_user_info(monkeypatch):
    client = Claremont(api_key="cws_key")
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return {"email": "user@example.com"}

    monkeypatch.setattr(client, "_request", fake_request)
    result = client.authenticate()

    assert result["email"] == "user@example.com"
    assert calls[0][0] == "GET"
    assert calls[0][1].endswith("/api/user/info")


def test_register_is_not_exposed():
    assert not hasattr(Claremont, "register")


def test_logout_clears_credentials(monkeypatch):
    client = Claremont(bearer_token="jwt-token")

    def fake_request(method, url, **kwargs):
        return {}

    monkeypatch.setattr(client, "_request", fake_request)
    client.logout()

    assert client._token is None
    assert client._authenticated is False


def test_create_tunnel_parses_session_key_and_sets_active(monkeypatch):
    client = Claremont(api_key="cws_key")

    def fake_request(method, url, **kwargs):
        assert method == "POST"
        assert url.endswith("/api/tunnels")
        assert kwargs["data"]["remote_host"] == "example.com"
        return {
            "tunnel_id": "tun_123",
            "status": "active",
            "ipv4_address": "23.142.172.2",
            "created_at": "2026-01-01T00:00:00Z",
            "keys": {"session_key": "session-value"},
        }

    monkeypatch.setattr(client, "_request", fake_request)
    tunnel = client.create_tunnel(8080, "example.com", 443)

    assert tunnel.tunnel_id == "tun_123"
    assert tunnel.session_key == "session-value"
    assert tunnel.ipv4_address == "23.142.172.2"
    assert client._active_tunnel_id == "tun_123"


def test_send_tunnel_data_round_trip(monkeypatch):
    client = Claremont(api_key="cws_key")
    client._active_tunnel_id = "tun_123"
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return {"success": True, "data": "aGVsbG8=", "tx_bytes": 5, "rx_bytes": 5}

    monkeypatch.setattr(client, "_request", fake_request)
    reply = client.send_tunnel_data(b"hello")

    assert reply == b"hello"
    assert calls[0][0] == "POST"
    assert calls[0][1].endswith("/api/tunnels/tun_123/send")
    assert calls[0][2]["json_body"]["data"] == "aGVsbG8="


def test_receive_tunnel_data_returns_bytes(monkeypatch):
    client = Claremont(api_key="cws_key")
    client._active_tunnel_id = "tun_123"

    monkeypatch.setattr(
        client,
        "_request",
        lambda method, url, **kwargs: {"success": True, "data": "d29ybGQ="},
    )
    assert client.receive_tunnel_data() == b"world"


def test_close_tunnel_clears_active(monkeypatch):
    client = Claremont(api_key="cws_key")
    client._active_tunnel_id = "tun_123"

    monkeypatch.setattr(client, "_request", lambda method, url, **kwargs: {"status": "closed"})
    result = client.close_tunnel()

    assert result["status"] == "closed"
    assert client._active_tunnel_id is None


def test_receive_data_returns_none_when_empty(monkeypatch):
    client = Claremont(api_key="cws_key")
    client._active_tunnel_id = "tun_123"
    monkeypatch.setattr(
        client, "_request", lambda method, url, **kwargs: {"success": True, "data": ""}
    )
    assert client.receive_data() is None


def test_byoip_helpers(monkeypatch):
    client = Claremont(api_key="cws_key")

    monkeypatch.setattr(client, "list_byoip_ranges", lambda: [{"cidr": "23.142.172.0/24"}])
    ips = client.get_available_ipv4s(limit=3)
    assert ips == ["23.142.172.1", "23.142.172.2", "23.142.172.3"]


def test_get_available_ipv4s_prefers_server_allocations(monkeypatch):
    client = Claremont(api_key="cws_key")
    monkeypatch.setattr(
        client,
        "list_byoip_ranges",
        lambda: [{"cidr": "23.142.172.0/24", "available_ips": ["23.142.172.42"]}],
    )
    assert client.get_available_ipv4s(limit=1) == ["23.142.172.42"]


def test_create_tunnel_public_port(monkeypatch):
    client = Claremont(api_key="cws_key")
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append(kwargs)
        return {
            "tunnel_id": "tun_public",
            "public_port": 8443,
            "public_url": "http://149.28.210.7:8443",
        }

    monkeypatch.setattr(client, "_request", fake_request)
    port = 8443
    tunnel = client.create_tunnel(8080, "100.67.6.49", 8088, public_port=port)

    assert calls[0]["data"]["public_port"] == port
    assert tunnel.public_port == port
    assert tunnel.url == f"http://149.28.210.7:{port}"


def test_byoip_accepts_second_ccn_network(monkeypatch):
    client = Claremont(api_key="cws_key")
    seen = {}

    def fake_request(method, url, **kwargs):
        seen.update(kwargs.get("data") or {})
        return {"status": "configured"}

    monkeypatch.setattr(client, "_request", fake_request)
    client.configure_byoip("143.203.16.42", domain="edge.example")
    assert seen["ip_address"] == "143.203.16.42"


def test_byoip_rejects_outside_ccn_networks():
    client = Claremont(api_key="cws_key")
    try:
        client.configure_byoip("8.8.8.8")
    except ValueError as exc:
        assert "outside" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_create_tunnel_custom_domain_and_https(monkeypatch):
    client = Claremont(api_key="cws_key")
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return {
            "tunnel_id": "tun_domain",
            "ipv4_address": "23.142.172.2",
            "public_host": "23-142-172-2.sslip.io",
            "custom_domain": "app.example.com",
            "https_url": "https://app.example.com",
        }

    monkeypatch.setattr(client, "_request", fake_request)
    tunnel = client.create_tunnel(
        remote_host="100.67.6.49",
        remote_port=8090,
        custom_domain="app.example.com",
    )

    assert calls[0][2]["data"]["custom_domain"] == "app.example.com"
    assert tunnel.public_host == "23-142-172-2.sslip.io"
    assert tunnel.custom_domain == "app.example.com"
    assert tunnel.https_url == "https://app.example.com"
    assert tunnel.url == "https://app.example.com"


def test_update_tunnel_sets_and_clears_domain(monkeypatch):
    client = Claremont(api_key="cws_key")
    client._active_tunnel_id = "tun_domain"
    calls = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        domain = kwargs["data"]["custom_domain"] or None
        return {
            "tunnel_id": "tun_domain",
            "custom_domain": domain,
            "https_url": f"https://{domain}" if domain else None,
        }

    monkeypatch.setattr(client, "_request", fake_request)

    attached = client.update_tunnel(custom_domain="app.example.com")
    assert calls[0][0] == "PATCH"
    assert attached.custom_domain == "app.example.com"
    assert attached.https_url == "https://app.example.com"

    cleared = client.update_tunnel()
    assert calls[1][2]["data"]["custom_domain"] == ""
    assert cleared.custom_domain is None
