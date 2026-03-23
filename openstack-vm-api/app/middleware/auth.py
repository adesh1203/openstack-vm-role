"""
Authentication & Authorization middleware.

Strategy: API-key header for simplicity in the PoC.
The design is intentionally extensible — swap `verify_api_key` for
`verify_jwt_token` or OAuth2 by changing one import in the router.

Production notes
----------------
* API keys should be stored hashed in a database (bcrypt / argon2), not in config.
* Rotate keys via a /auth/rotate endpoint backed by a secrets manager.
* For multi-tenant SaaS, each key maps to a project/tenant, enabling per-tenant
  rate limiting and audit logs.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)
settings = get_settings()

_api_key_scheme = APIKeyHeader(name=settings.api_key_header, auto_error=False)


async def verify_api_key(api_key: str | None = Security(_api_key_scheme)) -> str:
    """
    FastAPI dependency that validates the X-API-Key header.

    Usage
    -----
        @router.get("/protected")
        async def protected(key: str = Depends(verify_api_key)):
            ...

    Returns the validated API key (can be used for audit logging).
    """
    if not api_key:
        logger.warning("missing_api_key")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "MISSING_API_KEY",
                "message": f"Provide a valid API key in the '{settings.api_key_header}' header",
            },
        )
    if api_key not in settings.api_keys_list:
        logger.warning("invalid_api_key", key_prefix=api_key[:6])
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "INVALID_API_KEY", "message": "API key rejected"},
        )
    return api_key


# Re-export for convenience
AuthDep = Depends(verify_api_key)
