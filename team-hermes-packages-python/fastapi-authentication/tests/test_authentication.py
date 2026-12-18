import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from importlib.metadata import distribution
from importlib.resources import files
from typing import Annotated, Any

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from team_hermes.core import UnauthorizedException

from team_hermes.fastapi_authentication import Authentication, AuthenticationConfig, User

ISSUER = "https://identity.example"
AUDIENCE = "my-api"


def test_distribution_and_typing_marker() -> None:
    package = distribution("team-hermes-fastapi-authentication")
    assert package.metadata["Requires-Python"] == ">=3.12"
    assert files("team_hermes.fastapi_authentication").joinpath("py.typed").is_file()


@pytest.fixture
def key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def authentication(monkeypatch: pytest.MonkeyPatch, key: rsa.RSAPrivateKey) -> Authentication:
    def get(url: str) -> httpx.Response:
        return httpx.Response(
            200,
            json={"issuer": ISSUER, "jwks_uri": f"{ISSUER}/keys"},
            request=httpx.Request("GET", url),
        )

    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    jwk["kid"] = "test-key"
    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [jwk]})
    return Authentication(
        AuthenticationConfig(
            authorization_url=f"{ISSUER}/authorize",
            token_url=f"{ISSUER}/token",
            well_known_url=f"{ISSUER}/discovery",
            audience=AUDIENCE,
        )
    )


@pytest.fixture
def token(key: rsa.RSAPrivateKey) -> Callable[..., str]:
    def make_token(**claims: Any) -> str:
        payload = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "exp": datetime.now(UTC) + timedelta(minutes=5),
            "sub": "user-1",
            "name": "Example User",
            "email": "user@example.com",
            **claims,
        }
        return jwt.encode(payload, key, algorithm="RS256", headers={"kid": "test-key"})

    return make_token


def test_generic_token_and_fastapi_security(authentication: Authentication, token: Callable[..., str]) -> None:
    app = FastAPI()

    @app.get("/whoami")
    def whoami(user: Annotated[User, Depends(authentication.authenticate)]) -> User:
        return user

    response = TestClient(app).get("/whoami", headers={"Authorization": f"Bearer {token(roles=['reader'])}"})
    assert response.status_code == 200
    assert response.json() == {
        "user_id": "user-1",
        "email": "user@example.com",
        "roles": ["reader"],
        "name": "Example User",
    }
    security = app.openapi()["components"]["securitySchemes"]["OAuth2AuthorizationCodeBearer"]
    assert security["flows"]["authorizationCode"]["authorizationUrl"] == f"{ISSUER}/authorize"


def test_microsoft_claim_mapping(
    authentication: Authentication, token: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    issuer = "https://login.microsoftonline.com/tenant/v2.0"
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url: httpx.Response(
            200, json={"issuer": issuer, "jwks_uri": f"{ISSUER}/keys"}, request=httpx.Request("GET", url)
        ),
    )
    user = authentication.authenticate(
        token(iss=issuer, oid="object-id", preferred_username="entra@example.com", roles=["admin"])
    )
    assert user.user_id == "object-id"
    assert user.email == "entra@example.com"
    assert user.roles == ["admin"]


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "wrong-audience"},
        {"iss": "https://other.example"},
        {"exp": datetime(2000, 1, 1, tzinfo=UTC)},
        {"email": None},
    ],
)
def test_invalid_token_is_unauthorized(
    authentication: Authentication, token: Callable[..., str], claims: dict[str, Any]
) -> None:
    with pytest.raises(UnauthorizedException):
        authentication.authenticate(token(**claims))


def test_missing_or_untrusted_token_is_unauthorized(authentication: Authentication) -> None:
    with pytest.raises(UnauthorizedException):
        authentication.authenticate(None)

    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    forged = jwt.encode(
        {"iss": ISSUER, "aud": AUDIENCE, "sub": "user", "email": "user@example.com", "name": "User"},
        other_key,
        algorithm="RS256",
        headers={"kid": "test-key"},
    )
    with pytest.raises(UnauthorizedException):
        authentication.authenticate(forged)


def test_discovery_failure_is_unauthorized(
    authentication: Authentication, token: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(httpx, "get", lambda url: httpx.Response(503, request=httpx.Request("GET", url)))
    with pytest.raises(UnauthorizedException):
        authentication.authenticate(token())


def test_authentication_instances_do_not_share_discovery(
    authentication: Authentication, token: Callable[..., str], monkeypatch: pytest.MonkeyPatch
) -> None:
    assert authentication.authenticate(token()).user_id == "user-1"
    monkeypatch.setattr(
        httpx,
        "get",
        lambda url: httpx.Response(
            200,
            json={"issuer": "https://other.example", "jwks_uri": f"{ISSUER}/keys"},
            request=httpx.Request("GET", url),
        ),
    )
    other = Authentication(authentication.config)
    with pytest.raises(UnauthorizedException):
        other.authenticate(token())
