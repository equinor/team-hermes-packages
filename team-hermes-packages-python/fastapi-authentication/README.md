# Team Hermes FastAPI Authentication

OAuth2 authorization-code integration and OpenID Connect JWT validation for FastAPI.
Requires Python 3.12+.

## Installation

```shell
uv add team-hermes-fastapi-authentication
```

## Usage

```python
from fastapi import Depends, FastAPI
from team_hermes.fastapi_authentication import Authentication, AuthenticationConfig, User

authentication = Authentication(
    AuthenticationConfig(
        authorization_url="https://identity.example/authorize",
        token_url="https://identity.example/token",
        well_known_url="https://identity.example/.well-known/openid-configuration",
        audience="my-api",
    )
)
app = FastAPI()

@app.get("/whoami")
def whoami(user: User = Depends(authentication.authenticate)) -> User:
    return user
```

The discovery document supplies the expected issuer and JWKS URL. Tokens must
have a valid RS256 signature, issuer, and configured audience. Microsoft Entra
tokens use `oid`, `name`, and `preferred_username`; other providers use `sub`,
`name`, and `email`. Both may supply `roles`. Set `microsoft_issuer` in the
configuration to change the Microsoft issuer marker or to an empty string to
disable that claim mapping. The issuer is always validated against discovery.

Missing or invalid credentials and discovery failures raise
`team_hermes.core.UnauthorizedException`; configure an exception handler for
your application. Discovery and JWKS clients are cached per `Authentication`
instance for 24 hours. `authentication.oauth2_scheme` is exposed for FastAPI
dependency overrides.

## Development

From the repository root:

```shell
mise run python:test -- fastapi-authentication/tests
mise run python:test:fastapi-authentication
mise run python:lint
mise run python:typecheck
```
