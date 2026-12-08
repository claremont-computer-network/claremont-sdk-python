# Claremont

A minimal Python SDK for the Claremont Computer Network API.

[![CI](https://github.com/claremont-computer-network/claremont-sdk-python/actions/workflows/ci.yml/badge.svg)](https://github.com/claremont-computer-network/claremont-sdk-python/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/claremont)](https://pypi.org/project/claremont/)

Full guide: [Hosting a tunnel with `claremont`](https://github.com/claremont-computer-network/claremont-sdk-python/blob/main/docs/tunnels.md)

## Install

```bash
pip install claremont
```

## Authenticate

Create an API key in the dashboard, then:

```python
from claremont import Claremont

client = Claremont(api_key="cws_...")
```

Or use an email and password:

```bash
export CLAREMONT_EMAIL="user@example.com"
export CLAREMONT_PASSWORD="password123"
```

```python
client = Claremont(email="user@example.com", password="password123")
client.authenticate()
```

## Expose a local service

Start whatever you want to serve, bound to `0.0.0.0`, then create a tunnel to
it:

```bash
python3 -m http.server 8080 --bind 0.0.0.0
```

```python
tunnel = client.create_tunnel(
    remote_host="your-host.example.com",  # address the relay connects to
    remote_port=8080,
)

print(tunnel.public_url)  # http://<public-ip>
print(tunnel.https_url)   # https://<hostname>.claremontcomputer.net
```

Open `tunnel.https_url`. Certificates are issued and renewed automatically; no
DNS or TLS setup is needed. `tunnel.url` returns the HTTPS URL when available.

`remote_host` must be reachable from the relay, not from your own machine. If
the service runs on your laptop, use a public IP or VPN address — not
`localhost`.

## Use your own domain

Point DNS at the tunnel (a `CNAME` to `tunnel.public_host` or an `A` record to
`tunnel.ipv4_address`), then attach it:

```python
tunnel = client.update_tunnel(tunnel.tunnel_id, custom_domain="app.example.com")
print(tunnel.https_url)  # https://app.example.com
```

Pass `custom_domain="app.example.com"` to `create_tunnel` to do both at once.
Keep the DNS record unproxied so the certificate can be issued.

## CLI

```bash
claremont login --api-key cws_...
claremont tunnel create --remote-host your-host.example.com --remote-port 8080
claremont tunnel list
claremont tunnel close tun_123
```

## Manage tunnels

```python
client.list_tunnels()                    # all tunnels
client.get_tunnel(tunnel.tunnel_id)      # one tunnel + stats
client.close_tunnel(tunnel.tunnel_id)    # stop exposing it
```

## More

- Full walkthrough, custom domains, and troubleshooting: [`docs/tunnels.md`](https://github.com/claremont-computer-network/claremont-sdk-python/blob/main/docs/tunnels.md)
- API documentation: <https://claremontcomputer.net/docs>

## License

GPL-3.0
