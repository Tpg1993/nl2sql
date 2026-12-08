import os
from datetime import datetime, timedelta, timezone
from typing import Optional
import jwt
import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

# Load JWT config from environment
SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "7b2cbf9d4edd05070f64748b0bc10a11f2a36d2e")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))

# Optional Enterprise OIDC / SSO configuration (Okta, Entra ID, Google)
OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "")
OIDC_AUDIENCE = os.environ.get("OIDC_AUDIENCE", "")
OIDC_JWKS_URL = os.environ.get("OIDC_JWKS_URL", "")
OIDC_SHARED_SECRET = os.environ.get("OIDC_SHARED_SECRET", "")


def map_oidc_groups_to_role(groups: list) -> str:
    """Maps IdP group claims to platform RBAC roles."""
    lowered = {str(g).lower() for g in (groups or [])}
    if any(k in lowered for k in ("admin", "admins", "ehr-admins", "data-admins")):
        return "admin"
    if any(k in lowered for k in ("doctor", "doctors", "clinicians", "ehr-doctors")):
        return "doctor"
    return "researcher"


def validate_oidc_token(token: str) -> Optional[dict]:
    """Validates an external OIDC/SSO JWT via JWKS (RS256) or shared secret (HS256)."""
    issuer = os.environ.get("OIDC_ISSUER", OIDC_ISSUER)
    audience = os.environ.get("OIDC_AUDIENCE", OIDC_AUDIENCE)
    jwks_url = os.environ.get("OIDC_JWKS_URL", OIDC_JWKS_URL)
    shared_secret = os.environ.get("OIDC_SHARED_SECRET", OIDC_SHARED_SECRET)

    if not issuer:
        return None

    decode_kwargs = {"issuer": issuer}
    if audience:
        decode_kwargs["audience"] = audience

    payload = None
    if jwks_url:
        jwk_client = jwt.PyJWKClient(jwks_url)
        signing_key = jwk_client.get_signing_key_from_jwt(token)
        payload = jwt.decode(token, signing_key.key, algorithms=["RS256"], **decode_kwargs)
    elif shared_secret:
        payload = jwt.decode(token, shared_secret, algorithms=["HS256"], **decode_kwargs)
    else:
        return None

    username = payload.get("preferred_username") or payload.get("email") or payload.get("sub")
    groups = payload.get("groups", [])
    role = payload.get("role") or map_oidc_groups_to_role(groups)
    attrs = payload.get("attributes") or {}
    if "department_id" in payload and "department_id" not in attrs:
        attrs["department_id"] = payload["department_id"]
    if "tenant_id" in payload and "tenant_id" not in attrs:
        attrs["tenant_id"] = payload["tenant_id"]

    return {
        "username": username,
        "role": role,
        "attributes": attrs,
        "auth_provider": "oidc",
    }


def get_sso_status() -> dict:
    issuer = os.environ.get("OIDC_ISSUER", OIDC_ISSUER)
    return {
        "oidc_enabled": bool(issuer),
        "issuer": issuer or None,
        "audience": os.environ.get("OIDC_AUDIENCE", OIDC_AUDIENCE) or None,
        "jwks_configured": bool(os.environ.get("OIDC_JWKS_URL", OIDC_JWKS_URL)),
    }

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies a plain password against its hashed representation using bcrypt."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False

def get_password_hash(password: str) -> str:
    """Generates a bcrypt hash of the password."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Creates a signed JSON Web Token (JWT) with expiration claim."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)

# Bearer Authorization Scheme
security_scheme = HTTPBearer(auto_error=False)

def get_current_user(credentials: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme)) -> dict:
    """FastAPI dependency to extract and validate the JWT bearer token from requests, returning user context."""
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token authentication failed: subject missing.",
                headers={"WWW-Authenticate": "Bearer"},
            )
        return {
            "username": username,
            "role": payload.get("role", "researcher"),
            "attributes": payload.get("attributes", {})
        }
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except jwt.InvalidTokenError:
        try:
            oidc_user = validate_oidc_token(token)
            if oidc_user:
                return oidc_user
        except Exception:
            pass
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid signature or malformed token.",
            headers={"WWW-Authenticate": "Bearer"},
        )

