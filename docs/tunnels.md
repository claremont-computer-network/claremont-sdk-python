# Hosting a tunnel with `claremont`

This guide walks through exposing a local web service on the public internet
with a Claremont SecureRelay tunnel. You get:

- a dedicated public IPv4 address for the tunnel,
- an HTTPS URL on `<dashed-ip>.claremontcomputer.net`,
- optional support for your own domain (`app.example.com`).

TLS certificates are obtained automatically. There is no certbot to run and no
reverse proxy to configure on your machine.

## How it works

```text
browser ──HTTPS──▶ relay (terminates TLS, routes by hostname)
                    │
                    ▼
        remote_host:remote_port  (your machine or server)
```

The relay dials `remote_host:remote_port` **from the relay itself**, not from
your machine. That is the single most important thing to get right:

- If the service runs on a cloud VM, use that VM's public IP or a hostname that
  resolves to it.
- If it runs behind NAT on your own network, use an address the relay can
  actually reach (a public IP or a VPN address), **not** `localhost`/`127.0.0.1`.
- The service must listen on `0.0.0.0`, not only `127.0.0.1`.

## Prerequisites

- Python 3.8+.
- A SecureRelay API key (dashboard → API keys).
- The port you want to expose, reachable from the relay.

## Install

From this branch (until `0.5.0` is released):

```bash
git clone --branch feat/securerelay-tunnels \
  https://github.com/claremont-computer-network/claremont-sdk-python.git
cd claremont-sdk-python
python3 -m venv .venv
. .venv/bin/activate
pip install -e .
```

Once released:

```bash
pip install --upgrade claremont
```

Set your credentials:

```bash
export CLAREMONT_API_KEY="cws_..."
# Optional, defaults to the production API:
export CLAREMONT_RELAY_URL="https://api.claremontcomputer.net"
```

## 1. Start the service you want to expose

```bash
mkdir -p ~/mysite && cd ~/mysite
echo '<h1>Hello from a Claremont tunnel</h1>' > index.html
python3 -m http.server 8080 --bind 0.0.0.0
```

Check that it is reachable at the address the relay will use:

```bash
curl http://your-host.example.com:8080/
```

If that fails, fix networking before creating the tunnel.

## 2. Create the tunnel

```python
from claremont import Claremont

client = Claremont(api_key="cws_...")

tunnel = client.create_tunnel(
    remote_host="your-host.example.com",  # address the relay dials
    remote_port=8080,                     # your service's port
    public_port=80,                       # optional, 80 is the default
)
print(tunnel.tunnel_id)   # tun_...
print(tunnel.public_url)  # http://<public-ip>
print(tunnel.https_url)   # https://<hostname>.claremontcomputer.net
```

Open `tunnel.https_url`. The first request may take a few seconds while the
certificate is issued; after that it is cached.

`Tunnel.url` returns the HTTPS URL when one is available.

### Using the CLI

```bash
claremont tunnel create --remote-host your-host.example.com --remote-port 8080
claremont tunnel list
claremont status
```

### Sending raw data

Tunnels can also carry bytes directly, which is useful for non-HTTP protocols:

```python
tunnel = client.create_tunnel(remote_host="example.com", remote_port=80)
reply = client.send_tunnel_data(b"GET / HTTP/1.0\r\n\r\n", tunnel.tunnel_id)
print(reply.decode(errors="replace"))
```

`send_tunnel_data`/`receive_tunnel_data` use base64 over the API, so keep
payloads reasonably small. For large or bidirectional traffic, rely on the
public forwarding URL instead.

## 3. Use your own domain (optional)

1. Point DNS at the tunnel. Either:

   - CNAME `app.example.com` → the tunnel's `public_host`, or
   - A `app.example.com` → the tunnel's `ipv4_address`.

   Keep the DNS record unproxied (DNS-only) so the ACME validation reaches the
   relay instead of terminating at your DNS provider.

2. Attach the domain:

```python
client.update_tunnel(tunnel.tunnel_id, custom_domain="app.example.com")
print(tunnel.https_url)  # https://app.example.com
```

CLI:

```bash
claremont tunnel domain tun_123 app.example.com
claremont tunnel domain tun_123            # remove it
```

The certificate for the custom domain is issued on the first HTTPS request,
provided the DNS record resolves to the relay.

You can also pass `custom_domain=` directly to `create_tunnel`.

## 4. Manage tunnels

```python
client.list_tunnels()                     # all active tunnels
client.get_tunnel(tunnel.tunnel_id)       # one tunnel + traffic stats
client.connect_tunnel(tunnel.tunnel_id)   # open the forwarding socket
client.close_tunnel(tunnel.tunnel_id)     # close and stop exposing it
```

CLI equivalents:

```bash
claremont tunnel list
claremont tunnel close tun_123
```

Tunnel metadata is persisted, so `list_tunnels()` shows tunnels again after a
restart. The forwarding socket itself is tied to the running server, so
reconnect (and keep the service running) if traffic stops after a restart.

## Troubleshooting

**`https://...claremontcomputer.net` cannot resolve**

DNS may not be set up for that hostname. Check with:

```bash
dig +short <hostname>.claremontcomputer.net
```

A stale negative cache on your own machine can also cause this. Flush your
resolver cache (`sudo resolvectl flush-caches` on Linux) and retry.

**502 / empty reply / connection reset**

The relay could not connect to `remote_host:remote_port`. Check that the
service is running, bound to `0.0.0.0`, and reachable from the relay.

**The public URL times out**

Make sure the requested `public_port` is one the relay exposes (default `80`),
and that `public_url` shows an allocated address.

**"Not secure" in the browser**

You are using the HTTP URL by IP. Use `tunnel.https_url` instead. Certificates
are only issued for hostnames, not bare IP addresses.

**Certificate issuance fails**

The hostname must resolve to the relay before the certificate authority can
validate it. Verify the DNS record, and that it is DNS-only (unproxied). Then
retry; issuance is retried on the next request.

## Security notes

- A tunnel publishes the target service to the internet. Do not expose
  dashboards or admin interfaces without their own authentication.
- HTTP on `public_port` is plain text. Use the HTTPS URL for anything sensitive.
- TLS terminates at the relay; traffic from the relay to
  `remote_host:remote_port` is not encrypted unless the service itself speaks
  TLS.
