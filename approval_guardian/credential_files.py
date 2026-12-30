"""Shared name-only policy for files that must never be read by an AI action."""
from __future__ import annotations

from pathlib import PurePath


# ProviderManager reads Gemini and Claude API keys from settings.json.
_CREDENTIAL_NAMES = frozenset({
    ".git-credentials", ".netrc", ".npmrc", ".pypirc", "_netrc", "auth.json",
    "credentials.json", "id_dsa", "id_ecdsa", "id_ed25519", "id_rsa",
    "settings.json", "settings.local.json", "token.json",
})
_CREDENTIAL_SUFFIXES = frozenset({
    ".env", ".jks", ".key", ".keystore", ".p12", ".pem", ".pfx", ".ppk",
})
_CREDENTIAL_MARKERS = (
    "api-key", "api_key", "apikey", "credential", "password", "private-key",
    "private_key", "secret",
)
# Source and documentation may be named after credentials without holding them.
_SOURCE_SUFFIXES = frozenset({
    ".js", ".jsx", ".md", ".ps1", ".py", ".pyi", ".rst", ".ts", ".tsx",
})


def is_credential_like(target: PurePath) -> bool:
    """Classify by name only, denying every .env variant including templates."""

    name = target.name.lower()
    suffix = target.suffix.lower()
    return (
        name.startswith(".env")
        or name in _CREDENTIAL_NAMES
        or suffix in _CREDENTIAL_SUFFIXES
        or (
            suffix not in _SOURCE_SUFFIXES
            and any(marker in name for marker in _CREDENTIAL_MARKERS)
        )
    )
