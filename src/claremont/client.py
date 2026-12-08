"""
Claremont SDK for Python

Public client for Claremont Computer Network services.

API requests require explicit credentials: a Bearer JWT, an API key, or an
email/password pair that is exchanged for an API JWT. A passwordless browser
session is never accepted by the API.

Usage:
    pip install claremont
    from claremont import Claremont

    client = Claremont(api_key="cws_...")
    print(client.list_downloads())
"""

from __future__ import annotations

import base64
import ipaddress
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Self

try:
    import requests  # type: ignore[import-untyped]

    USE_REQUESTS = True
except ImportError:
    USE_REQUESTS = False

HTTP_UNAUTHORIZED = 401

__version__ = "0.5.0"
__all__ = [
    "AuthError",
    "Claremont",
    "ClaremontError",
    "Secret",
    "SecretError",
    "Tunnel",
    "TunnelError",
]

logger = logging.getLogger(__name__)
# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class ClaremontError(Exception):
    """Base exception for all Claremont SDK errors."""


class AuthError(ClaremontError):
    """Authentication or authorization failed."""


class SecretError(ClaremontError):
    """Failed to retrieve or decrypt a secret."""


class TunnelError(ClaremontError):
    """Tunnel creation or management failed."""


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class Tunnel:
    """Represents an active SecureRelay tunnel."""

    tunnel_id: str
    local_port: int
    remote_host: str
    remote_port: int
    status: str = "active"
    created_at: str = ""
    ipv4_address: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    session_key: str | None = None
    public_port: int | None = None
    public_url: str | None = None
    public_host: str | None = None
    custom_domain: str | None = None
    https_url: str | None = None

    @property
    def url(self) -> str:
        if self.https_url:
            return self.https_url
        if self.public_url:
            return self.public_url
        return f"https://{self.remote_host}:{self.remote_port}"


@dataclass
class Secret:
    """Represents an encrypted secret from the Key Server."""

    name: str
    value: str
    category: str = ""
    environment: str = "production"
    expires_at: str | None = None
    last_accessed: str | None = None


# ---------------------------------------------------------------------------
# Main client
# ---------------------------------------------------------------------------


class Claremont:
    """
    Public client for Claremont services.

    Parameters
    ----------
    email : str, optional
        Your Claremont email, used with *password* to obtain an API JWT.
    password : str, optional
        Your Claremont password, used only for explicit API login.
    api_key : str, optional
        API key sent as ``X-Api-Key``.
    bearer_token : str, optional
        API-issued JWT sent as ``Authorization: Bearer <token>``.
    key_server_url : str, optional
        URL of the Claremont Key Server. Defaults to
        ``https://api.claremontcomputer.net``.
    relay_url : str, optional
        URL of the CWS API. Defaults to ``https://api.claremontcomputer.net``.
    timeout : float
        HTTP request timeout in seconds.
    """

    def __init__(
        self,
        email: str | None = None,
        password: str | None = None,
        api_key: str | None = None,
        bearer_token: str | None = None,
        *,
        key_server_url: str | None = None,
        relay_url: str | None = None,
        timeout: float = 30.0,
        retries: int = 3,
    ):
        self.email = email or os.environ.get("CLAREMONT_EMAIL")
        self._password = password or os.environ.get("CLAREMONT_PASSWORD")
        self._api_key = api_key or os.environ.get("CLAREMONT_API_KEY")
        self._token = bearer_token or os.environ.get("CLAREMONT_TOKEN")
        self.key_server_url = (
            key_server_url
            or os.environ.get("CLAREMONT_KEY_SERVER_URL")
            or "https://api.claremontcomputer.net"
        )
        self.relay_url = (
            relay_url
            or os.environ.get("CLAREMONT_RELAY_URL")
            or "https://api.claremontcomputer.net"
        )
        self.timeout = timeout
        self.retries = retries
        self._authenticated = False
        self._active_tunnel_id: str | None = None

    # -- bootstrap ----------------------------------------------------------

    def _auth_headers(self) -> dict[str, str]:
        """Return headers for explicit API credentials only."""
        if self._token:
            return {"Authorization": f"Bearer {self._token}"}
        if self._api_key:
            return {"X-Api-Key": self._api_key}
        return {}

    def _require_credentials(self) -> None:
        """Fail before a request when no explicit API credential is configured."""
        if not self._token and not self._api_key and not (self.email and self._password):
            raise AuthError(
                "Provide bearer_token, api_key, or email+password before calling the Claremont API."
            )

    # -- HTTP helpers -------------------------------------------------------
    def _request(
        self,
        method: str,
        url: str,
        *,
        data: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        hdrs = dict(headers or {})
        hdrs["Content-Type"] = "application/json"
        hdrs.update(self._auth_headers())

        body = json_body if json_body is not None else data

        if USE_REQUESTS:
            last_err: Exception | None = None
            for attempt in range(1, self.retries + 1):
                try:
                    resp = requests.request(
                        method,
                        url,
                        json=body,
                        headers=hdrs,
                        timeout=self.timeout,
                        verify=True,
                    )
                    resp.raise_for_status()
                    return resp.json() if resp.text else {}
                except requests.exceptions.RequestException as exc:
                    last_err = exc
                    if exc.response is not None and exc.response.status_code == HTTP_UNAUTHORIZED:
                        self._token = None
                    time.sleep(min(2**attempt, 8))
            raise ClaremontError(f"Request failed after {self.retries} retries: {last_err}")
        else:
            body_bytes = json.dumps(body).encode() if body else None
            req = urllib.request.Request(url, data=body_bytes, headers=hdrs, method=method)

            last_err = None
            for attempt in range(1, self.retries + 1):
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        raw = resp.read().decode()
                        return json.loads(raw) if raw else {}
                except urllib.error.HTTPError as exc:
                    last_err = exc
                    if exc.code == HTTP_UNAUTHORIZED:
                        self._token = None
                    time.sleep(min(2**attempt, 8))
                except urllib.error.URLError as exc:
                    last_err = exc
                    time.sleep(min(2**attempt, 8))

            raise ClaremontError(f"Request failed after {self.retries} retries: {last_err}")

    # -- Key Server ---------------------------------------------------------

    def _fetch_key_server_secret(self, name: str) -> str | None:
        """Retrieve a Key Server secret. This does not grant API access."""
        url = f"{self.key_server_url}/api/v1/secrets/{name}"
        try:
            req = urllib.request.Request(url, method="GET")
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode())
                return data.get("value")
        except (
            urllib.error.URLError,
            json.JSONDecodeError,
            ValueError,
            KeyError,
        ) as exc:
            logger.debug("Key server secret lookup failed for %s: %s", name, exc)
            return None

    # -- Public API ---------------------------------------------------------

    def authenticate(self) -> dict[str, Any]:
        """Validate explicit API credentials and mark the client authenticated."""
        if self._token:
            result = self._request("GET", f"{self.relay_url}/api/user/info")
            self._authenticated = True
            return result

        if self._api_key:
            result = self._request("GET", f"{self.relay_url}/api/user/info")
            self._authenticated = True
            return result

        if self.email and self._password:
            result = self._request(
                "POST",
                f"{self.relay_url}/api/auth/login",
                json_body={"email": self.email, "password": self._password},
            )
            self._token = result.get("access_token") or result.get("token")
            if not self._token:
                raise AuthError("Login did not return an API token")
            self._authenticated = True
            return result

        raise AuthError(
            "Provide bearer_token, api_key, or email+password. "
            "A passwordless browser session does not authorize API requests."
        )

    def login(self, password: str) -> dict[str, Any]:
        """Exchange email and password for an API-issued Bearer JWT."""
        if not self.email:
            raise AuthError("Email required for password login")
        self._password = password
        return self.authenticate()

    def logout(self) -> dict[str, Any]:
        """Clear local credentials and invalidate a Bearer token if present."""
        result: dict[str, Any] = {}
        if self._token:
            result = self._request("POST", f"{self.relay_url}/api/auth/logout")
        self._token = None
        self._api_key = None
        self._password = None
        self._authenticated = False
        return result

    # -- Tunnels ------------------------------------------------------------

    @staticmethod
    def _extract_session_key(result: Any) -> str | None:
        if not isinstance(result, dict):
            return None
        key = result.get("session_key")
        if not key and isinstance(result.get("keys"), dict):
            key = result["keys"].get("session_key")
        return key

    def create_tunnel(
        self,
        local_port: int = 0,
        remote_host: str = "localhost",
        remote_port: int = 80,
        protocol: str = "tcp",
        ipv4_address: str | None = None,
        metadata: dict[str, Any] | None = None,
        public_port: int | None = None,
        custom_domain: str | None = None,
    ) -> Tunnel:
        """
        Create an encrypted SecureRelay tunnel.

        Parameters
        ----------
        local_port : int
            Local port label. Not needed for public tunnels, which are reached
            through the allocated ``public_url``.
        remote_host : str
            Hostname or IP reachable from the relay node.
        remote_port : int
            Port on *remote_host* to forward to.
        protocol : str
            ``tcp`` or ``udp``.
        ipv4_address : str, optional
            Specific IPv4 address to bind on the relay.
        metadata : dict, optional
            Arbitrary key-value pairs attached to the tunnel.
        public_port : int, optional
            Public TCP port exposed by CWS (defaults to 80).
        custom_domain : str, optional
            Your own domain name (e.g. ``app.example.com``). Point a CNAME or
            A record at the tunnel's ``ipv4_address`` before using it, then CWS
            obtains a TLS certificate on demand.

        Returns
        -------
        Tunnel
        """
        self._require_credentials()
        merged_metadata = dict(metadata) if metadata else {}
        payload: dict[str, Any] = {
            "local_port": local_port,
            "remote_host": remote_host,
            "remote_port": remote_port,
            "protocol": protocol,
            "metadata": merged_metadata,
        }
        if ipv4_address is not None:
            payload["ipv4_address"] = ipv4_address
        if public_port is not None:
            payload["public_port"] = public_port
        if custom_domain:
            payload["custom_domain"] = custom_domain

        result = self._request("POST", f"{self.relay_url}/api/tunnels", data=payload)
        resolved_ipv4 = (
            result.get("ipv4_address")
            if isinstance(result, dict) and result.get("ipv4_address") is not None
            else ipv4_address
        )
        tunnel = Tunnel(
            tunnel_id=result.get("tunnel_id", "") if isinstance(result, dict) else "",
            local_port=local_port,
            remote_host=remote_host,
            remote_port=remote_port,
            status=result.get("status", "active") if isinstance(result, dict) else "active",
            created_at=result.get("created_at", "") if isinstance(result, dict) else "",
            ipv4_address=resolved_ipv4,
            metadata=merged_metadata,
            session_key=self._extract_session_key(result),
            public_port=result.get("public_port") if isinstance(result, dict) else None,
            public_url=result.get("public_url") if isinstance(result, dict) else None,
            public_host=result.get("public_host") if isinstance(result, dict) else None,
            custom_domain=result.get("custom_domain") if isinstance(result, dict) else None,
            https_url=result.get("https_url") if isinstance(result, dict) else None,
        )
        self._active_tunnel_id = tunnel.tunnel_id or None
        return tunnel

    def list_tunnels(self) -> list[Tunnel]:
        """List all active tunnels for the authenticated user."""
        self._require_credentials()
        result = self._request("GET", f"{self.relay_url}/api/tunnels")
        return [
            Tunnel(
                tunnel_id=t.get("id") or t.get("tunnel_id", ""),
                local_port=t.get("local_port", 0),
                remote_host=t.get("remote_host", ""),
                remote_port=t.get("remote_port", 0),
                status=t.get("status", ""),
                created_at=t.get("created_at", ""),
                ipv4_address=t.get("ipv4_address"),
                metadata=t.get("metadata") or {},
                session_key=self._extract_session_key(t),
                public_port=t.get("public_port"),
                public_url=t.get("public_url"),
                public_host=t.get("public_host"),
                custom_domain=t.get("custom_domain"),
                https_url=t.get("https_url"),
            )
            for t in result.get("tunnels", [])
        ]

    def _resolve_tunnel_id(self, tunnel_id: str | None) -> str:
        resolved = tunnel_id or self._active_tunnel_id
        if not resolved:
            raise TunnelError("No tunnel ID provided and no active tunnel is set")
        return resolved

    def get_tunnel(self, tunnel_id: str | None = None) -> Tunnel:
        """Fetch a single tunnel by ID (defaults to the active tunnel)."""
        self._require_credentials()
        resolved = self._resolve_tunnel_id(tunnel_id)
        result = self._request("GET", f"{self.relay_url}/api/tunnels/{resolved}")
        return Tunnel(
            tunnel_id=result.get("id") or result.get("tunnel_id", resolved),
            local_port=result.get("local_port", 0),
            remote_host=result.get("remote_host", ""),
            remote_port=result.get("remote_port", 0),
            status=result.get("status", ""),
            created_at=result.get("created_at", ""),
            ipv4_address=result.get("ipv4_address"),
            metadata=result.get("metadata") or {},
            session_key=self._extract_session_key(result),
            public_port=result.get("public_port"),
            public_url=result.get("public_url"),
            public_host=result.get("public_host"),
            custom_domain=result.get("custom_domain"),
            https_url=result.get("https_url"),
        )

    def update_tunnel(
        self, tunnel_id: str | None = None, *, custom_domain: str | None = None
    ) -> Tunnel:
        """Attach or clear a custom domain on an existing tunnel.

        Point the domain at the tunnel's ``ipv4_address`` with a CNAME or A
        record first.  Pass ``None`` or an empty string to remove it.
        """
        self._require_credentials()
        resolved = self._resolve_tunnel_id(tunnel_id)
        result = self._request(
            "PATCH",
            f"{self.relay_url}/api/tunnels/{resolved}",
            data={"custom_domain": custom_domain or ""},
        )
        return Tunnel(
            tunnel_id=result.get("id") or result.get("tunnel_id", resolved),
            local_port=result.get("local_port", 0),
            remote_host=result.get("remote_host", ""),
            remote_port=result.get("remote_port", 0),
            status=result.get("status", ""),
            created_at=result.get("created_at", ""),
            ipv4_address=result.get("ipv4_address"),
            metadata=result.get("metadata") or {},
            session_key=self._extract_session_key(result),
            public_port=result.get("public_port"),
            public_url=result.get("public_url"),
            public_host=result.get("public_host"),
            custom_domain=result.get("custom_domain"),
            https_url=result.get("https_url"),
        )

    def connect_tunnel(
        self, tunnel_id: str | None = None, *, local_port: int = 0
    ) -> dict[str, Any]:
        """Ask CWS to open the tunnel's forwarding socket."""
        self._require_credentials()
        resolved = self._resolve_tunnel_id(tunnel_id)
        result = self._request(
            "POST",
            f"{self.relay_url}/api/tunnels/{resolved}/connect",
            json_body={"local_port": local_port},
        )
        self._active_tunnel_id = resolved
        return result

    def send_tunnel_data(
        self,
        data: bytes,
        tunnel_id: str | None = None,
        *,
        timeout: float = 2.0,
    ) -> bytes:
        """Send bytes through a SecureRelay tunnel and return the reply."""
        self._require_credentials()
        resolved = self._resolve_tunnel_id(tunnel_id)
        result = self._request(
            "POST",
            f"{self.relay_url}/api/tunnels/{resolved}/send",
            json_body={
                "data": base64.b64encode(data).decode(),
                "timeout": timeout,
            },
        )
        self._active_tunnel_id = resolved
        encoded = result.get("data", "") if isinstance(result, dict) else ""
        return base64.b64decode(encoded) if encoded else b""

    def receive_tunnel_data(
        self,
        tunnel_id: str | None = None,
        *,
        timeout: float = 5.0,
    ) -> bytes:
        """Receive pending bytes from a SecureRelay tunnel."""
        self._require_credentials()
        resolved = self._resolve_tunnel_id(tunnel_id)
        result = self._request(
            "POST",
            f"{self.relay_url}/api/tunnels/{resolved}/receive",
            json_body={"timeout": timeout},
        )
        encoded = result.get("data", "") if isinstance(result, dict) else ""
        return base64.b64decode(encoded) if encoded else b""

    # Convenience aliases matching the Claremont tunnel client.
    def send_data(self, data: bytes, tunnel_id: str | None = None) -> bytes:
        return self.send_tunnel_data(data, tunnel_id)

    def receive_data(self, tunnel_id: str | None = None, *, timeout: float = 5.0) -> bytes | None:
        data = self.receive_tunnel_data(tunnel_id, timeout=timeout)
        return data or None

    def close_tunnel(self, tunnel_id: str | None = None) -> dict[str, Any]:
        """Close an active tunnel (defaults to the active tunnel)."""
        self._require_credentials()
        resolved = self._resolve_tunnel_id(tunnel_id)
        result = self._request("DELETE", f"{self.relay_url}/api/tunnels/{resolved}")
        if resolved == self._active_tunnel_id:
            self._active_tunnel_id = None
        return result

    def relay_status(self) -> dict[str, Any]:
        """Return SecureRelay control-plane status for this account."""
        self._require_credentials()
        return self._request("GET", f"{self.relay_url}/api/status")

    # -- Secrets ------------------------------------------------------------

    def get_secret(self, name: str, *, environment: str = "production") -> Secret:
        """
        Fetch an encrypted secret from the Key Server.

        The value is returned decrypted.  The SDK never writes secrets to disk.
        """
        self._require_credentials()
        url = f"{self.key_server_url}/api/v1/secrets/{name}"
        result = self._request("GET", url)
        return Secret(
            name=result.get("name", name),
            value=result.get("value", ""),
            category=result.get("category", ""),
            environment=result.get("environment", environment),
            expires_at=result.get("expires_at"),
            last_accessed=result.get("last_accessed"),
        )

    def list_secrets(
        self, *, category: str | None = None, environment: str = "production"
    ) -> list[Secret]:
        """List available secret names (values are **not** returned)."""
        self._require_credentials()
        params = {"environment": environment}
        if category:
            params["category"] = category
        qs = urllib.parse.urlencode(params)
        result = self._request("GET", f"{self.key_server_url}/api/v1/secrets?{qs}")
        return [
            Secret(
                name=s["name"],
                value="",
                category=s.get("category", ""),
                environment=s.get("environment", ""),
            )
            for s in result
        ]

    # -- Context manager ----------------------------------------------------

    def __enter__(self) -> Self:
        self.authenticate()
        return self

    def __exit__(self, *exc: object) -> None:
        try:
            self.logout()
        except (ClaremontError, OSError) as err:
            logger.debug("Logout failed on context exit: %s", err)

    # ---------------------------------------------------------------------------
    # BYOIP Support (from secure-relay)
    # ---------------------------------------------------------------------------

    BYOIP_NETWORKS = (
        ipaddress.IPv4Network("23.142.172.0/24"),
        ipaddress.IPv4Network("143.203.16.0/22"),
    )
    BYOIP_NETWORK = BYOIP_NETWORKS[0]

    def configure_byoip(self, ip_address: str, domain: str | None = None) -> dict[str, Any]:
        """Configure BYOIP binding for anycast configurations."""
        self._require_credentials()
        addr = ipaddress.IPv4Address(ip_address)
        if not any(addr in net for net in self.BYOIP_NETWORKS):
            ranges = ", ".join(str(net) for net in self.BYOIP_NETWORKS)
            raise ValueError(f"{ip_address} is outside {ranges}")
        return self._request(
            "POST",
            f"{self.relay_url}/api/byoip/configure",
            data={
                "ip_address": str(addr),
                "domain": domain,
            },
        )

    def list_byoip_ranges(self) -> list[dict[str, Any]]:
        """List available BYOIP ranges."""
        self._require_credentials()
        return self._request("GET", f"{self.relay_url}/api/byoip/ranges").get("ranges", [])

    def configure_exit_node(self, enabled: bool = True) -> dict[str, Any]:
        """Configure this as an exit node for traffic routing."""
        self._require_credentials()
        return self._request(
            "POST",
            f"{self.relay_url}/api/exit-node/configure",
            data={
                "enabled": enabled,
            },
        )

    def configure_subnet_router(
        self, network: str, description: str | None = None
    ) -> dict[str, Any]:
        """Expose a local network to remote clients."""
        self._require_credentials()
        net = ipaddress.IPv4Network(network, strict=False)
        return self._request(
            "POST",
            f"{self.relay_url}/api/subnet/configure",
            data={
                "network": str(net),
                "description": description,
            },
        )

    # ---------------------------------------------------------------------------
    # Telemetry (base)
    # ---------------------------------------------------------------------------

    def track_event(self, event_name: str, properties: dict[str, Any] | None = None) -> None:
        """Track an analytics event."""
        self._require_credentials()
        self._request(
            "POST",
            f"{self.relay_url}/api/telemetry/events",
            data={
                "event": event_name,
                "properties": properties or {},
            },
        )

    def track_tunnel_created(self, tunnel_id: str, local_port: int, remote_port: int) -> None:
        """Track tunnel creation event."""
        self.track_event(
            "tunnel_created",
            {
                "tunnel_id": tunnel_id,
                "local_port": local_port,
                "remote_port": remote_port,
            },
        )

    def track_tunnel_closed(self, tunnel_id: str) -> None:
        """Track tunnel closure event."""
        self.track_event("tunnel_closed", {"tunnel_id": tunnel_id})

    # ---------------------------------------------------------------------------
    # Simplified API (from simplify-client)
    # ---------------------------------------------------------------------------

    def list_all(self) -> list[Tunnel]:
        """List all tunnels (simplified API)."""
        return self.list_tunnels()

    def status(self, tunnel_id: str | None = None) -> dict[str, Any]:
        """Get tunnel status (simplified API)."""
        if tunnel_id:
            return self._request("GET", f"{self.relay_url}/api/tunnels/{tunnel_id}")
        return self._request("GET", f"{self.relay_url}/api/status")

    # ---------------------------------------------------------------------------
    # Downloads/Uploads
    # ---------------------------------------------------------------------------

    def list_downloads(self) -> list[dict[str, Any]]:
        """List available downloads."""
        return self._request("GET", f"{self.relay_url}/api/downloads")

    def upload_file(self, file_path: str, *, filename: str | None = None) -> dict[str, Any]:
        """Upload a file."""
        import os

        if not os.path.exists(file_path):
            raise ClaremontError(f"File not found: {file_path}")

        name = filename or os.path.basename(file_path)
        with open(file_path, "rb") as f:
            content = f.read()

        url = f"{self.relay_url}/api/upload"
        import io

        # Build multipart request manually
        boundary = "----ClaremontBoundary"
        body = io.BytesIO()
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'.encode())
        body.write(b"Content-Type: application/octet-stream\r\n\r\n")
        body.write(content)
        body.write(f"\r\n--{boundary}--\r\n".encode())

        self._require_credentials()
        hdrs = {
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        }
        hdrs.update(self._auth_headers())

        if USE_REQUESTS:
            resp = requests.post(url, data=body.getvalue(), headers=hdrs, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        else:
            req = urllib.request.Request(url, data=body.getvalue(), headers=hdrs, method="POST")
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())

    def download_file(self, filename: str) -> bytes:
        """Download a file."""
        self._require_credentials()
        url = f"{self.relay_url}/api/download/{filename}"
        hdrs = {}
        hdrs.update(self._auth_headers())

        if USE_REQUESTS:
            resp = requests.get(url, headers=hdrs, timeout=self.timeout)
            resp.raise_for_status()
            return resp.content
        else:
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()

    # ---------------------------------------------------------------------------
    # Admin API (requires admin access)
    # ---------------------------------------------------------------------------

    def list_users(self) -> list[dict[str, Any]]:
        """List all users (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/users")

    def create_user(self, email: str, password: str = "default") -> dict[str, Any]:
        """Create a new user (admin only)."""
        return self._request(
            "POST",
            f"{self.relay_url}/api/admin/users",
            data={
                "email": email,
                "password": password,
            },
        )

    def delete_user(self, user_id: int) -> dict[str, Any]:
        """Delete a user (admin only)."""
        return self._request("DELETE", f"{self.relay_url}/api/admin/users/{user_id}")

    def list_telemetry(self) -> list[dict[str, Any]]:
        """List telemetry records (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/telemetry")

    def admin_status(self) -> dict[str, Any]:
        """Get admin API status (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/status")

    def list_admin_secrets(self) -> list[dict[str, Any]]:
        """List auth tokens/secrets (admin only)."""
        data = self._request("GET", f"{self.relay_url}/api/admin/secrets")
        return data.get("secrets", []) if isinstance(data, dict) else list(data)

    def list_api_keys(self) -> list[dict[str, Any]]:
        """List API keys (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/keys")

    def create_api_key(self, name: str = "admin-key") -> dict[str, Any]:
        """Create an API key (admin only)."""
        return self._request("POST", f"{self.relay_url}/api/admin/keys", data={"name": name})

    def delete_api_key(self, key_id: int) -> dict[str, Any]:
        """Delete an API key (admin only)."""
        return self._request("DELETE", f"{self.relay_url}/api/admin/keys/{key_id}")

    def create_user_no_password(self, email: str, role: str = "user") -> dict[str, Any]:
        """Create user without password - requires password reset on first login."""
        return self._request(
            "POST",
            f"{self.relay_url}/api/admin/users/no-password",
            data={
                "email": email,
                "role": role,
            },
        )

    def admin_upload_file(self, user_email: str, file_path: str) -> dict[str, Any]:
        """Upload a file for a user (admin only)."""
        import os

        if not os.path.exists(file_path):
            raise ClaremontError(f"File not found: {file_path}")

        name = os.path.basename(file_path)
        with open(file_path, "rb") as f:
            content = f.read()

        url = f"{self.relay_url}/api/admin/uploads/{user_email}"
        import io

        boundary = "----ClaremontBoundary"
        body = io.BytesIO()
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'.encode())
        body.write(b"Content-Type: application/octet-stream\r\n\r\n")
        body.write(content)
        body.write(f"\r\n--{boundary}--\r\n".encode())

        self._require_credentials()
        hdrs = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        hdrs.update(self._auth_headers())

        if USE_REQUESTS:
            resp = requests.post(url, data=body.getvalue(), headers=hdrs, timeout=self.timeout)
            resp.raise_for_status()
            return resp.json()
        else:
            req = urllib.request.Request(url, data=body.getvalue(), headers=hdrs, method="POST")
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode())

    def admin_list_user_files(self, user_email: str) -> list[dict[str, Any]]:
        """List files for a user (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/files/{user_email}")

    def admin_delete_user_file(self, user_email: str, filename: str) -> dict[str, Any]:
        """Delete a file for a user (admin only)."""
        return self._request("DELETE", f"{self.relay_url}/api/admin/files/{user_email}/{filename}")

    def admin_get_chats(self, user_email: str) -> list[dict[str, Any]]:
        """List all chat messages for a user (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/chat/{user_email}")

    def admin_create_chat(
        self, user_email: str, message: str, timestamp: str | None = None
    ) -> dict[str, Any]:
        """Create a chat message for a user (admin only)."""
        data = {"message": message}
        if timestamp:
            data["timestamp"] = timestamp
        return self._request(
            "POST", f"{self.relay_url}/api/admin/chat/{user_email}", json_body=data
        )

    def admin_get_chat(self, user_email: str, message_id: int) -> dict[str, Any]:
        """Get a specific chat message (admin only)."""
        return self._request("GET", f"{self.relay_url}/api/admin/chat/{user_email}/{message_id}")

    def admin_update_chat(self, user_email: str, message_id: int, message: str) -> dict[str, Any]:
        """Update a chat message (admin only)."""
        return self._request(
            "PUT",
            f"{self.relay_url}/api/admin/chat/{user_email}/{message_id}",
            json_body={"message": message},
        )

    def admin_delete_chat(self, user_email: str, message_id: int) -> dict[str, Any]:
        """Delete a chat message (admin only)."""
        return self._request("DELETE", f"{self.relay_url}/api/admin/chat/{user_email}/{message_id}")

    # -- IPv4 Selection & BYOIP Helpers -------------------------------------

    def get_available_ipv4s(  # noqa: PLR0912
        self,
        network: str | ipaddress.IPv4Network | None = None,
        limit: int = 32,
    ) -> list[str]:
        """
        Return candidate IPv4 addresses from configured BYOIP ranges or a given network.
        """
        if network is not None:
            net = (
                network
                if isinstance(network, ipaddress.IPv4Network)
                else ipaddress.IPv4Network(network, strict=False)
            )
            return [str(host) for _, host in zip(range(limit), net.hosts(), strict=False)]

        candidates: list[str] = []
        try:
            ranges = self.list_byoip_ranges()
            for entry in ranges:
                if not isinstance(entry, dict):
                    continue
                allocated = entry.get("available_ips")
                if isinstance(allocated, list):
                    for item in allocated:
                        try:
                            ip_str = str(ipaddress.IPv4Address(item))
                        except (ipaddress.AddressValueError, TypeError):
                            continue
                        if ip_str not in candidates:
                            candidates.append(ip_str)
                        if len(candidates) >= limit:
                            return candidates
                if entry.get("ip_address"):
                    ip_str = str(ipaddress.IPv4Address(entry["ip_address"]))
                    if ip_str not in candidates:
                        candidates.append(ip_str)
                cidr = entry.get("cidr") or entry.get("network") or entry.get("range")
                if cidr:
                    net = ipaddress.IPv4Network(cidr, strict=False)
                    for host in net.hosts():
                        ip_str = str(host)
                        if ip_str not in candidates:
                            candidates.append(ip_str)
                        if len(candidates) >= limit:
                            return candidates
        except (ClaremontError, ValueError):
            pass

        if not candidates:
            for net in self.BYOIP_NETWORKS:
                for host in net.hosts():
                    candidates.append(str(host))
                    if len(candidates) >= limit:
                        return candidates

        return candidates

    def select_ipv4(
        self,
        options: list[str] | None = None,
        prompt: str = "Select an IPv4 address (or enter a custom IPv4): ",
    ) -> str:
        """
        Prompt the user in the terminal to choose an IPv4 address from *options*
        or enter a custom valid IPv4 address.
        """
        choices = options if options is not None else self.get_available_ipv4s()
        if choices:
            print("Available IPv4 addresses:")
            for idx, addr in enumerate(choices, start=1):
                print(f"  [{idx}] {addr}")

        while True:
            raw = input(prompt).strip()
            if not raw and choices:
                return choices[0]

            if raw.isdigit() and choices:
                idx = int(raw) - 1
                if 0 <= idx < len(choices):
                    return choices[idx]
                print(f"Enter a number between 1 and {len(choices)}, or a valid IPv4 address.")
                continue

            try:
                return str(ipaddress.IPv4Address(raw))
            except ipaddress.AddressValueError:
                print(f"Invalid IPv4 address: {raw!r}. Try again.")

    def create_tunnel_interactive(
        self,
        local_port: int,
        remote_host: str = "localhost",
        remote_port: int = 80,
        protocol: str = "tcp",
        ipv4_address: str | None = None,
        network: str | ipaddress.IPv4Network | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Tunnel:
        """
        Create a tunnel after letting the user select an IPv4 address if one
        was not explicitly provided.
        """
        chosen_ip = (
            str(ipaddress.IPv4Address(ipv4_address))
            if ipv4_address is not None
            else self.select_ipv4(self.get_available_ipv4s(network=network))
        )
        merged_meta = dict(metadata or {})
        merged_meta["ipv4_address"] = chosen_ip

        return self.create_tunnel(
            local_port=local_port,
            remote_host=remote_host,
            remote_port=remote_port,
            protocol=protocol,
            ipv4_address=chosen_ip,
            metadata=merged_meta,
        )
