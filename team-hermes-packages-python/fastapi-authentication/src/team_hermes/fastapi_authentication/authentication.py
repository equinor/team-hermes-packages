"""OpenID Connect token validation and FastAPI security dependencies."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from threading import RLock
from typing import Annotated, Any

import httpx
import jwt
from cachetools import TTLCache, cached
from fastapi import Security
from fastapi.security import OAuth2AuthorizationCodeBearer
from pydantic import BaseModel, ValidationError

from team_hermes.core import UnauthorizedException

logger = logging.getLogger(__name__)


class User(BaseModel):
    """Authenticated identity."""

    user_id: str
    email: str
    roles: list[str] = []
    name: str

    def __hash__(self) -> int:
        return hash(type(self.user_id))

    @property
    def short_name(self) -> str:
        """Return the normalized first part of the email."""
        return self.email.split(" ")[0].lower()


@dataclass(frozen=True)
class AuthenticationConfig:
    """Endpoints and audience used to validate access tokens."""

    authorization_url: str
    token_url: str
    well_known_url: str
    audience: str | list[str]
    microsoft_issuer: str = "login.microsoftonline.com"


class Authentication:
    """Create isolated token validation and FastAPI security dependencies."""

    def __init__(self, config: AuthenticationConfig) -> None:
        self.config = config
        self.oauth2_scheme = OAuth2AuthorizationCodeBearer(
            authorizationUrl=config.authorization_url,
            tokenUrl=config.token_url,
            auto_error=False,
        )

        @cached(cache=TTLCache(maxsize=1, ttl=timedelta(hours=24).total_seconds()), lock=RLock())
        def discovery() -> dict[str, Any]:
            try:
                response = httpx.get(config.well_known_url)
                response.raise_for_status()
                document = response.json()
                if not isinstance(document, dict) or not isinstance(document.get("issuer"), str):
                    raise ValueError("OpenID Connect configuration must contain an issuer")
                if not isinstance(document.get("jwks_uri"), str):
                    raise ValueError("OpenID Connect configuration must contain a JWKS URI")
                return document
            except (httpx.HTTPError, ValueError) as error:
                logger.error("Failed to fetch OpenID Connect configuration from %s: %s", config.well_known_url, error)
                raise UnauthorizedException from error

        @cached(cache=TTLCache(maxsize=1, ttl=timedelta(hours=24).total_seconds()), lock=RLock())
        def jwk_client() -> jwt.PyJWKClient:
            return jwt.PyJWKClient(discovery()["jwks_uri"])

        def authenticate(token: Annotated[str | None, Security(self.oauth2_scheme)]) -> User:
            if not token:
                raise UnauthorizedException
            try:
                payload = jwt.decode(
                    token,
                    jwk_client().get_signing_key_from_jwt(token).key,
                    algorithms=["RS256"],
                    issuer=discovery()["issuer"],
                    audience=config.audience,
                )
                if config.microsoft_issuer and config.microsoft_issuer in payload["iss"]:
                    return User(
                        user_id=payload["oid"],
                        name=payload["name"],
                        email=payload["preferred_username"],
                        roles=payload.get("roles", []),
                    )
                return User(user_id=payload["sub"], **payload)
            except (jwt.PyJWTError, ValidationError, KeyError, TypeError) as error:
                logger.warning("Failed to authenticate JWT: %s", error)
                raise UnauthorizedException from error

        self.authenticate: Callable[..., User] = authenticate
