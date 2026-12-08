# Save Garage cloud adapter. Device-code protocol helpers are MIT-licensed; see ms_auth/MIT-LICENSE.txt.
"""Hosted Microsoft device-code login; credentials and keys remain in process memory only."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import httpx

from .common import ToolError
from .ms_auth.oauth import DeviceCodePrompt, MsaToken, poll_for_token, request_device_code
from .ms_auth.signing import XboxRequestSigner
from .ms_auth.xbox import XboxToken, authenticate_device, authenticate_user, authorize_xsts
from .ms_auth.oauth import OAuthError
from .ms_auth.xbox import XboxAuthError


@dataclass(frozen=True)
class DeviceLogin:
    signer: XboxRequestSigner
    prompt: DeviceCodePrompt
    expires_at: datetime


def start_device_login(client: httpx.Client) -> DeviceLogin:
    """Request a user code from Microsoft; never return or log the OAuth device_code."""
    signer = XboxRequestSigner()
    prompt = request_device_code(client)
    if not re.fullmatch(r"[A-Z0-9-]{4,32}", prompt.user_code, flags=re.I):
        raise ToolError("Microsoft returned an invalid device sign-in code")
    return DeviceLogin(
        signer=signer,
        prompt=prompt,
        expires_at=datetime.now(timezone.utc) + timedelta(seconds=prompt.expires_in),
    )


def finish_device_login(client: httpx.Client, pending: DeviceLogin) -> "DeviceIdentity":
    """Complete MSA -> DeviceToken -> UserToken -> XSTS with one ephemeral P-256 proof key."""
    prompt = pending.prompt
    try:
        msa_token: MsaToken = poll_for_token(client, prompt)
        device_token: XboxToken = authenticate_device(client, pending.signer, device_type="Win32", device_version="0.0.0")
        user_token: XboxToken = authenticate_user(client, msa_token.access_token, signer=pending.signer)
        xsts_token: XboxToken = authorize_xsts(
            client,
            user_token.token,
            device_token=device_token.token,
            signer=pending.signer,
        )
        return DeviceIdentity(pending.signer, xsts_token)
    except (OAuthError, XboxAuthError, httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
        # OAuth response descriptions and HTTP exceptions are not trusted as log-safe strings.
        raise ToolError("Microsoft/Xbox sign-in failed (" + type(exc).__name__ + ")") from None


class DeviceIdentity:
    """Storage-compatible identity; only the minimum live XSTS and signing key are retained in RAM."""
    strategy = "device-code-p256"
    sandbox = "RETAIL"
    relying_party = "http://xboxlive.com"
    native_signing = False
    device_present = True

    def __init__(self, signer: XboxRequestSigner, xsts_token: XboxToken):
        self.signer = signer
        self.token = xsts_token
        self.xuid = xsts_token.xuid
        self.gamertag = xsts_token.gamertag
        if not self.xuid or not self.token.user_hash:
            raise ToolError("Microsoft sign-in did not return an Xbox profile")

    def validate(self):
        if self.token.is_expired():
            raise ToolError("Xbox cloud sign-in expired; sign in again")

    def summary(self):
        self.validate()
        return {
            "xuid": self.xuid,
            "gamertag": self.gamertag,
            "strategy": self.strategy,
            "server_profile_verified": True,
            "signature": True,
            "sandbox": self.sandbox,
            "device_present": True,
            "credential_source": "Microsoft device-code sign-in; in-memory session",
        }
