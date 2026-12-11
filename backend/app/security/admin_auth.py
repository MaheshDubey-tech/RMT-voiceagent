"""Admin API authentication and role-based access control (RBAC)."""

import hmac
from dataclasses import dataclass
from typing import Callable, List, Optional

import httpx
import jwt
from fastapi import Depends, Header, HTTPException, status

from app.config import Settings, get_settings
from app.database.repository import DatabaseRepository, get_repository


@dataclass
class AdminPrincipal:
    """Authenticated administrator identity and role."""

    user_id: str
    email: str
    role: str
    auth_method: str


async def _verify_supabase_jwt(token: str, settings: Settings) -> Optional[dict]:
    """Verify a Supabase Auth access token via Supabase Auth API."""
    if not settings.supabase_url or not settings.supabase_anon_key:
        return None
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    headers = {
        "Authorization": f"Bearer {token}",
        "apikey": settings.supabase_anon_key,
    }
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url, headers=headers)
        if resp.status_code == 200:
            return resp.json()
    except Exception:
        return None
    return None


async def get_current_admin(
    authorization: Optional[str] = Header(default=None),
    x_admin_secret: Optional[str] = Header(default=None),
    settings: Settings = Depends(get_settings),
    repo: DatabaseRepository = Depends(get_repository),
) -> AdminPrincipal:
    """Authenticate an admin request via Supabase Bearer JWT or configured admin secret."""
    # 1. Backend-to-frontend or service admin secret (constant-time comparison)
    if x_admin_secret and settings.admin_api_secret:
        if hmac.compare_digest(x_admin_secret, settings.admin_api_secret):
            return AdminPrincipal(
                user_id="system-admin",
                email="admin@local",
                role="super_admin",
                auth_method="admin_secret",
            )

    # 2. Supabase Auth JWT
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
        if token:
            # Allow local test token signed with admin_api_secret in mock/test mode
            if settings.use_mock_providers:
                try:
                    decoded = jwt.decode(token, settings.admin_api_secret, algorithms=["HS256"])
                    return AdminPrincipal(
                        user_id=str(decoded.get("sub", "mock-admin")),
                        email=str(decoded.get("email", "admin@sample.edu")),
                        role=str(decoded.get("role", "admin")),
                        auth_method="mock_jwt",
                    )
                except jwt.PyJWTError:
                    pass

            user_info = await _verify_supabase_jwt(token, settings)
            if user_info and user_info.get("id"):
                admin_row = await repo.get_admin_by_auth_user_id(user_info["id"])
                if not admin_row or not admin_row.get("is_active", False):
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Account is not an active administrator",
                    )
                return AdminPrincipal(
                    user_id=str(admin_row["id"]),
                    email=str(admin_row.get("email") or user_info.get("email", "")),
                    role=str(admin_row.get("role", "viewer")),
                    auth_method="supabase_jwt",
                )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid administrator authentication required",
    )


def require_roles(allowed_roles: List[str]) -> Callable:
    """FastAPI dependency factory enforcing RBAC roles."""

    async def _check_role(principal: AdminPrincipal = Depends(get_current_admin)) -> AdminPrincipal:
        if principal.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' lacks permission for this action",
            )
        return principal

    return _check_role
