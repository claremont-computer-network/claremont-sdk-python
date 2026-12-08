"""
Claremont - A minimal Python SDK for the Claremont Computer Network API.

Usage:
    from claremont import Claremont

    client = Claremont(api_key="your-api-key")
    client.login()
    response = client.get("/api/user/info")
"""

from .client import AuthError, Claremont, ClaremontError, Secret, SecretError, Tunnel, TunnelError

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
