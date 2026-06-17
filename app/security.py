"""Security utilities for authentication and authorization.

Provides JWT token generation, validation, and FastAPI dependency for route protection.

SECURITY NOTES:
- All API endpoints should use the verify_token dependency
- Tokens expire after 24 hours by default
- Use RS256 (asymmetric) in production with key rotation
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.config import settings

logger = logging.getLogger(__name__)

security = HTTPBearer()

# JWT Configuration
ALGORITHM = "HS256"
TOKEN_EXPIRATION_HOURS = 24


def create_access_token(
    data: Dict[str, Any],
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a JWT access token.
    
    Args:
        data: Claims to encode in the token (e.g., {"sub": "user_id"})
        expires_delta: Optional custom expiration time. Defaults to 24 hours.
        
    Returns:
        Encoded JWT token as string.
    """
    to_encode = data.copy()
    
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRATION_HOURS)
    
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    
    encoded_jwt = jwt.encode(
        to_encode,
        settings.secret_key,
        algorithm=ALGORITHM,
    )
    
    return encoded_jwt


def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    """Verify JWT token from Authorization header.
    
    FastAPI dependency that validates incoming JWT tokens.
    
    Args:
        credentials: HTTP Bearer credentials from request header.
        
    Returns:
        Decoded token payload.
        
    Raises:
        HTTPException: 401 if token is invalid, expired, or missing.
    """
    token = credentials.credentials
    
    try:
        payload = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[ALGORITHM],
        )
        return payload
        
    except jwt.ExpiredSignatureError:
        logger.warning("Received request with expired JWT token")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    except jwt.InvalidTokenError as e:
        logger.warning(f"Received request with invalid JWT token: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
        
    except Exception as e:
        logger.error(f"Unexpected error validating token: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


async def optional_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> Optional[Dict[str, Any]]:
    """Optional JWT verification for endpoints that work with or without authentication.
    
    Args:
        credentials: Optional HTTP Bearer credentials from request header.
        
    Returns:
        Decoded token payload if credentials provided, None otherwise.
        
    Raises:
        HTTPException: 401 if credentials provided but invalid.
    """
    if credentials is None:
        return None
    
    return verify_token(credentials)
