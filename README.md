# Claremont

A minimal Python SDK for the Claremont Computer Network API.

[![CI](https://github.com/claremont-computer-network/claremont-sdk-python/actions/workflows/ci.yml/badge.svg)](https://github.com/claremont-computer-network/claremont-sdk-python/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/claremont)](https://pypi.org/project/claremont/)

Full CWS documentation: <https://claremontcomputer.net/docs>

## Installation

```bash
pip install claremont
```

## Authentication

CWS API requests require explicit credentials. A passwordless browser session
is **not** API authentication.

- `Authorization: Bearer <JWT>` — API-issued JWT from `POST /api/auth/login`
  with a verified email and password, or a JWT passed directly to the SDK.
- `X-Api-Key: <key>` — API key created in the CWS dashboard.

Registration uses an email address and a LinkedIn profile URL. Registration
does not accept file uploads.

## Python usage

Use an API key:

```python
from claremont import Claremont

client = Claremont(api_key="cws_...")
client.authenticate()
print(client.list_downloads())
```

Use a Bearer JWT:

```python
from claremont import Claremont

client = Claremont(bearer_token="eyJ...")
print(client.list_downloads())
```

Exchange an email and password for an API JWT:

```python
from claremont import Claremont

client = Claremont(email="user@example.com", password="password123")
client.authenticate()
```

Registration is web-only. Use <https://claremontcomputer.net/login/register>; the SDK intentionally has no registration method.

## CLI usage

```bash
# Authenticate with an API key
claremont login --api-key cws_...

# Authenticate with a Bearer JWT
claremont login --token eyJ...

# Exchange email/password for an API JWT
claremont login user@example.com --password password123

# Clear local credentials
claremont logout

# SecureRelay status and tunnels
claremont status
claremont tunnel create --local-port 8080 --remote-host example.com --remote-port 80
claremont tunnel list
claremont tunnel send tun_123 "hello"
claremont tunnel close tun_123

# Show version
claremont -v
```

## Configuration

```python
client = Claremont(
    api_key="cws_...",
    relay_url="https://api.claremontcomputer.net",
    timeout=30.0,
)
```

Environment variables:

```bash
export CLAREMONT_API_KEY="cws_..."
export CLAREMONT_TOKEN="eyJ..."
export CLAREMONT_EMAIL="user@example.com"
export CLAREMONT_PASSWORD="password123"
export CLAREMONT_RELAY_URL="https://api.claremontcomputer.net"
```

## API reference

### `Claremont(...)`

- `email` — used with `password` to obtain an API JWT.
- `password` — used only for explicit API login.
- `api_key` — sent as `X-Api-Key`.
- `bearer_token` — sent as `Authorization: Bearer <token>`.
- `relay_url` — defaults to `https://api.claremontcomputer.net`.
- `timeout` / `retries` — request behavior.

### Core methods

- `authenticate()` — validates explicit credentials.
- `login(password)` — exchanges email/password for an API JWT.
- `logout()` — invalidates a Bearer token and clears local credentials.
- `list_downloads()` / `download_file(filename)` / `upload_file(file_path)`.
- `create_tunnel(...)` / `list_tunnels()` / `close_tunnel(...)`.
- `get_secret(name)` / `list_secrets()`.

### SecureRelay tunnels

CWS now runs the SecureRelay control plane server-side. The SDK is a thin
client: tunnel creation, IP allocation, forwarding, and cryptography stay on
the server.

```python
from claremont import Claremont

client = Claremont(api_key="cws_...")

tunnel = client.create_tunnel(
    local_port=8080,
    remote_host="example.com",
    remote_port=80,
    protocol="tcp",
)
print(tunnel.tunnel_id, tunnel.ipv4_address)

# Forward bytes through the tunnel and read the reply.
reply = client.send_tunnel_data(b"GET / HTTP/1.0\r\n\r\n")
print(reply.decode(errors="replace"))

# Optional: open the forwarding socket up front.
client.connect_tunnel(tunnel.tunnel_id)

# List / inspect / close.
for item in client.list_tunnels():
    print(item.tunnel_id, item.status)

print(client.get_tunnel(tunnel.tunnel_id))
print(client.relay_status())
client.close_tunnel(tunnel.tunnel_id)
```

Expose a tunnel on a public TCP port. Each tunnel gets its own Claremont
Computer Network BYOIP address, so `public_port` can stay `80` for every
tunnel:

```python
tunnel = client.create_tunnel(
    remote_host="100.67.6.49",   # host reachable from CWS
    remote_port=8088,            # local web server on that host
    public_port=80,              # port exposed by CWS (default)
)
print(tunnel.ipv4_address)       # e.g. 23.142.172.2
print(tunnel.public_url)         # http://23.142.172.2
print(tunnel.https_url)          # https://23-142-172-2.sslip.io
```

`tunnel.url` prefers the HTTPS URL when one is available.

### HTTPS

CWS terminates TLS on port 443 with an on-demand Let's Encrypt certificate.
Every tunnel gets an automatic hostname
(`23-142-172-2.claremontcomputer.net`), so HTTPS needs no per-tunnel DNS work —
just the wildcard record described in the CWS docs:

```python
tunnel = client.create_tunnel(remote_host="100.67.6.49", remote_port=8080)
print(tunnel.https_url)   # https://23-142-172-2.claremontcomputer.net
```

### Custom domains

Point your domain at the tunnel's BYOIP address with a `CNAME` or `A` record,
then attach it:

```python
tunnel = client.create_tunnel(
    remote_host="100.67.6.49",
    remote_port=8080,
    custom_domain="app.example.com",
)
print(tunnel.https_url)   # https://app.example.com

# Attach or change it later.
client.update_tunnel(tunnel.tunnel_id, custom_domain="www.example.com")

# Remove it.
client.update_tunnel(tunnel.tunnel_id, custom_domain=None)
```

```bash
claremont tunnel create --remote-host 100.67.6.49 --remote-port 8080 \
    --domain app.example.com
claremont tunnel domain tun_123 www.example.com
claremont tunnel domain tun_123        # clear
```

CWS checks the domain belongs to an active tunnel before issuing a certificate,
and routes requests to the right tunnel by `Host` header.

Available CCN ranges:

- `23.142.172.0/24` (NET-23-142-172-0-1)
- `143.203.16.0/22` (NET-143-203-16-0-1)

BYOIP helpers:

```python
client.list_byoip_ranges()
client.get_available_ipv4s(limit=5)
client.configure_byoip("23.142.172.42", domain="edge.example.com")
client.configure_exit_node(True)
client.configure_subnet_router("10.50.0.0/24", "lab")
```


### Admin methods

Admin methods require an admin role and `ADMIN_ENABLED=true` on CWS.

```python
client.list_users()
client.create_user("new@example.com", "password123")
client.delete_user(user_id)
client.list_api_keys()
client.create_api_key("my-key")
client.list_telemetry()
client.admin_get_chats("user@example.com")
```

## JWT verification

Third-party services can verify JWTs using the public JWKS endpoint:

```bash
curl https://api.claremontcomputer.net/.well-known/jwks.json
```

The SDK does not verify JWTs locally; it passes them to CWS as Bearer tokens.

## Development and releases

Install development dependencies and run tests:

```bash
pip install -e '.[dev]'
pytest
python -m build
```

Releases are tag-driven:

1. Update `version` in `pyproject.toml` and `__version__` in `src/claremont/client.py`.
2. Merge the change to `main`.
3. Push a matching tag, for example `git tag v0.3.0 && git push origin v0.3.0`.
4. CI must pass before `.github/workflows/release.yml` creates a GitHub Release
   and publishes to PyPI via Trusted Publishing.

Configure PyPI Trusted Publishing once with these values:

- Owner: `claremont-computer-network`
- Repository: `claremont-sdk-python`
- Workflow: `release.yml`
- Environment: `pypi`

GitHub Packages does not provide a native Python/PyPI registry; PyPI is the
canonical package registry and GitHub Releases hold the built artifacts.

## License

GPL-3.0
