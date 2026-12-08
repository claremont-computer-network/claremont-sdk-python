import argparse
import json
import os
import sys

try:
    from importlib.metadata import version

    def get_version():
        return version("claremont")
except ImportError:
    from pathlib import Path

    def get_version():
        try:
            pyproject = Path(__file__).parent.parent.parent / "pyproject.toml"
            for line in pyproject.read_text().splitlines():
                if line.startswith("version ="):
                    return line.split("=")[1].strip().strip('"')
        except OSError:
            pass
        return "unknown"


from claremont import Claremont


def login(args):
    client = Claremont(
        email=args.email or os.environ.get("CLAREMONT_EMAIL"),
        password=args.password or os.environ.get("CLAREMONT_PASSWORD"),
        api_key=args.api_key or os.environ.get("CLAREMONT_API_KEY"),
        bearer_token=args.token or os.environ.get("CLAREMONT_TOKEN"),
        relay_url=args.url,
    )
    result = client.authenticate()
    print(f"Authenticated: {result.get('email', 'API credential')}")
    sys.exit(0)


def logout(args):
    client = Claremont(
        bearer_token=args.token or os.environ.get("CLAREMONT_TOKEN"),
        api_key=args.api_key or os.environ.get("CLAREMONT_API_KEY"),
        relay_url=args.url,
    )
    client.logout()
    print("Logged out successfully.")
    sys.exit(0)


def _api_client(args):
    return Claremont(
        email=os.environ.get("CLAREMONT_EMAIL"),
        password=os.environ.get("CLAREMONT_PASSWORD"),
        api_key=os.environ.get("CLAREMONT_API_KEY"),
        bearer_token=os.environ.get("CLAREMONT_TOKEN"),
        relay_url=args.url,
    )


def tunnel_command(args):
    client = _api_client(args)
    if args.tunnel_command == "create":
        tunnel = client.create_tunnel(
            local_port=args.local_port,
            remote_host=args.remote_host,
            remote_port=args.remote_port,
            protocol=args.protocol,
            ipv4_address=args.ipv4,
            public_port=args.public_port,
            custom_domain=args.domain,
        )
        print(json.dumps(tunnel.__dict__, indent=2, default=str))
    elif args.tunnel_command == "list":
        print(json.dumps([t.__dict__ for t in client.list_tunnels()], indent=2, default=str))
    elif args.tunnel_command == "domain":
        tunnel = client.update_tunnel(args.tunnel_id, custom_domain=args.domain)
        print(json.dumps(tunnel.__dict__, indent=2, default=str))
    elif args.tunnel_command == "close":
        print(json.dumps(client.close_tunnel(args.tunnel_id), indent=2))
    elif args.tunnel_command == "send":
        reply = client.send_tunnel_data(args.text.encode(), args.tunnel_id)
        print(reply.decode(errors="replace"))
    else:
        raise SystemExit("tunnel command required")


def status_command(args):
    print(json.dumps(_api_client(args).relay_status(), indent=2))


def main():
    parser = argparse.ArgumentParser(prog="claremont")
    parser.add_argument("-v", "--version", action="store_true", help="Show version")
    parser.add_argument(
        "--url",
        default=os.environ.get("CLAREMONT_RELAY_URL", "https://api.claremontcomputer.net"),
        help="Base URL for the CWS API",
    )

    subparsers = parser.add_subparsers(dest="command", help="Commands")

    login_parser = subparsers.add_parser("login", help="Authenticate with explicit API credentials")
    login_parser.add_argument("email", nargs="?", help="Email address for password login")
    login_parser.add_argument("-p", "--password", help="Password for API login")
    login_parser.add_argument("--api-key", help="API key (or set CLAREMONT_API_KEY)")
    login_parser.add_argument("--token", help="Bearer JWT (or set CLAREMONT_TOKEN)")
    login_parser.set_defaults(func=login)

    logout_parser = subparsers.add_parser("logout", help="Clear local API credentials")
    logout_parser.add_argument("-t", "--token", help="Bearer token to invalidate")
    logout_parser.add_argument("--api-key", help="API key to clear")
    logout_parser.set_defaults(func=logout)

    status_parser = subparsers.add_parser("status", help="Show SecureRelay status")
    status_parser.set_defaults(func=status_command)

    tunnel_parser = subparsers.add_parser("tunnel", help="Manage SecureRelay tunnels")
    tunnel_sub = tunnel_parser.add_subparsers(dest="tunnel_command")

    create_parser = tunnel_sub.add_parser("create", help="Create a tunnel")
    create_parser.add_argument("--local-port", type=int, default=8080)
    create_parser.add_argument("--remote-host", default="localhost")
    create_parser.add_argument("--remote-port", type=int, default=80)
    create_parser.add_argument("--protocol", choices=["tcp", "udp"], default="tcp")
    create_parser.add_argument("--ipv4", help="BYOIP IPv4 address to bind")
    create_parser.add_argument(
        "--public-port", type=int, help="Public TCP port to expose the tunnel on"
    )
    create_parser.add_argument(
        "--domain", help="Custom domain to serve the tunnel on (e.g. app.example.com)"
    )
    create_parser.set_defaults(func=tunnel_command)

    list_parser = tunnel_sub.add_parser("list", help="List tunnels")
    list_parser.set_defaults(func=tunnel_command)

    domain_parser = tunnel_sub.add_parser(
        "domain", help="Attach or clear a custom domain on a tunnel"
    )
    domain_parser.add_argument("tunnel_id")
    domain_parser.add_argument(
        "domain", nargs="?", default="", help="Domain to attach (omit to clear)"
    )
    domain_parser.set_defaults(func=tunnel_command)

    close_parser = tunnel_sub.add_parser("close", help="Close a tunnel")
    close_parser.add_argument("tunnel_id")
    close_parser.set_defaults(func=tunnel_command)

    send_parser = tunnel_sub.add_parser("send", help="Send text through a tunnel")
    send_parser.add_argument("tunnel_id")
    send_parser.add_argument("text")
    send_parser.set_defaults(func=tunnel_command)

    args = parser.parse_args()

    if args.version:
        print(f"claremont {get_version()}")
        return

    if args.command:
        args.func(args)
    else:
        parser.print_usage()


if __name__ == "__main__":
    main()
