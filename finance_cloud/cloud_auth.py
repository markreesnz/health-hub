"""Single-user OAuth for the cloud Finance connector.

The MCP server is its own OAuth 2.1 authorisation server (the MCP SDK provides the
/register, /authorize, /token, /revoke and metadata endpoints). Only Claude's own
callback addresses may register. The person then signs in with GitHub, and a token is
issued only to the one GitHub account named in ALLOWED_GITHUB_LOGIN (and, when set,
ALLOWED_GITHUB_ID). Tokens are random and stored only as SHA-256 hashes on the volume;
refresh tokens rotate on every use.

Environment (set as host secrets, never committed):
  PUBLIC_URL             https://<app>.fly.dev (no trailing slash)
  GITHUB_CLIENT_ID       GitHub OAuth app client id
  GITHUB_CLIENT_SECRET   GitHub OAuth app client secret
  ALLOWED_GITHUB_LOGIN   the one GitHub login allowed in (case-insensitive)
  ALLOWED_GITHUB_ID      optional numeric GitHub user id (survives a login rename)
  AUTH_STATE_FILE        default /data/auth/state.json
  ALLOWED_REDIRECT_URIS  comma list; default Claude's two MCP callback addresses
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlencode, urlparse

import httpx
from pydantic import AnyHttpUrl
from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

SCOPE = 'finance'
ACCESS_TTL = 60 * 60            # 1 hour
REFRESH_TTL = 30 * 24 * 60 * 60  # 30 days, rotated on use
CODE_TTL = 5 * 60
PENDING_TTL = 10 * 60
MAX_CLIENTS = 20
DEFAULT_REDIRECTS = 'https://claude.ai/api/mcp/auth_callback,https://claude.com/api/mcp/auth_callback'
GITHUB_AUTHORIZE = 'https://github.com/login/oauth/authorize'
GITHUB_TOKEN = 'https://github.com/login/oauth/access_token'
GITHUB_USER = 'https://api.github.com/user'


def _env(name: str, default: str | None = None) -> str:
    value = os.environ.get(name, default)
    if not value:
        raise SystemExit(f'{name} must be set for the cloud Finance connector.')
    return value


def public_url() -> str:
    url = _env('PUBLIC_URL').rstrip('/')
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query:
        raise SystemExit('PUBLIC_URL must be a bare https:// origin.')
    return url


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Store:
    """Tiny JSON store on the volume. One process, so a lock plus atomic replace is enough."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    def load(self) -> dict:
        if not self.path.exists():
            return {'clients': {}, 'pending': {}, 'codes': {}, 'access': {}, 'refresh': {}}
        return json.loads(self.path.read_text())

    def save(self, data: dict) -> None:
        now = time.time()
        for bucket in ('pending', 'codes', 'access', 'refresh'):
            data[bucket] = {k: v for k, v in data[bucket].items() if v.get('expires_at', now + 1) > now}
        fd, tmp = tempfile.mkstemp(prefix='.auth', dir=self.path.parent)
        with os.fdopen(fd, 'w') as handle:
            json.dump(data, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


class GitHubSingleUserProvider:
    def __init__(self):
        self.base = public_url()
        self.resource = self.base + '/mcp'
        self.client_id = _env('GITHUB_CLIENT_ID')
        self.client_secret = _env('GITHUB_CLIENT_SECRET')
        self.allowed_login = _env('ALLOWED_GITHUB_LOGIN').lower()
        self.allowed_id = os.environ.get('ALLOWED_GITHUB_ID') or None
        self.redirects = {u.strip() for u in os.environ.get('ALLOWED_REDIRECT_URIS', DEFAULT_REDIRECTS).split(',') if u.strip()}
        self.store = Store(Path(os.environ.get('AUTH_STATE_FILE', '/data/auth/state.json')))

    # Client registration: Claude only.
    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self.store.lock:
            row = self.store.load()['clients'].get(client_id)
        return OAuthClientInformationFull.model_validate(row) if row else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(u) for u in (client_info.redirect_uris or [])]
        if not uris or any(u not in self.redirects for u in uris):
            raise RegistrationError('invalid_redirect_uri', 'Only Claude may register with this server.')
        with self.store.lock:
            data = self.store.load()
            clients = data['clients']
            if len(clients) >= MAX_CLIENTS:
                oldest = sorted(clients, key=lambda k: clients[k].get('client_id_issued_at') or 0)[0]
                clients.pop(oldest)
            clients[client_info.client_id] = client_info.model_dump(mode='json')
            self.store.save(data)

    # Authorisation: hand off to GitHub, come back to /github/callback.
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if str(params.redirect_uri) not in self.redirects:
            raise AuthorizeError('invalid_request', 'Unexpected redirect address.')
        pending_id = secrets.token_urlsafe(32)
        with self.store.lock:
            data = self.store.load()
            data['pending'][pending_id] = {
                'client_id': client.client_id,
                'state': params.state,
                'scopes': params.scopes or [SCOPE],
                'code_challenge': params.code_challenge,
                'redirect_uri': str(params.redirect_uri),
                'redirect_uri_provided_explicitly': params.redirect_uri_provided_explicitly,
                'resource': params.resource,
                'expires_at': time.time() + PENDING_TTL,
            }
            self.store.save(data)
        return GITHUB_AUTHORIZE + '?' + urlencode({
            'client_id': self.client_id,
            'redirect_uri': self.base + '/github/callback',
            'state': pending_id,
            'allow_signup': 'false',
        })

    async def github_callback(self, request: Request) -> Response:
        pending_id = request.query_params.get('state', '')
        code = request.query_params.get('code', '')
        with self.store.lock:
            data = self.store.load()
            pending = data['pending'].pop(pending_id, None)
            self.store.save(data)
        if not pending or pending['expires_at'] < time.time():
            return PlainTextResponse('This sign-in link has expired. Start again from Claude.', status_code=400)
        if not code:
            return RedirectResponse(construct_redirect_uri(pending['redirect_uri'], error='access_denied', state=pending['state']), status_code=302)
        try:
            async with httpx.AsyncClient(timeout=15) as http:
                token_response = await http.post(GITHUB_TOKEN, headers={'Accept': 'application/json'}, data={
                    'client_id': self.client_id, 'client_secret': self.client_secret,
                    'code': code, 'redirect_uri': self.base + '/github/callback'})
                github_token = token_response.json().get('access_token')
                if not github_token:
                    raise ValueError('no token')
                user = (await http.get(GITHUB_USER, headers={'Authorization': 'Bearer ' + github_token, 'Accept': 'application/vnd.github+json'})).json()
        except Exception:
            return PlainTextResponse('GitHub sign-in could not be completed. Start again from Claude.', status_code=502)
        login_ok = str(user.get('login', '')).lower() == self.allowed_login
        id_ok = self.allowed_id is None or str(user.get('id')) == str(self.allowed_id)
        if not (login_ok and id_ok):
            return RedirectResponse(construct_redirect_uri(pending['redirect_uri'], error='access_denied', state=pending['state']), status_code=302)
        auth_code = secrets.token_urlsafe(32)
        with self.store.lock:
            data = self.store.load()
            data['codes'][_hash(auth_code)] = {**{k: pending[k] for k in ('client_id', 'scopes', 'code_challenge', 'redirect_uri', 'redirect_uri_provided_explicitly', 'resource')},
                                              'subject': 'github:' + str(user.get('id')), 'expires_at': time.time() + CODE_TTL}
            self.store.save(data)
        return RedirectResponse(construct_redirect_uri(pending['redirect_uri'], code=auth_code, state=pending['state']), status_code=302)

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str) -> AuthorizationCode | None:
        with self.store.lock:
            row = self.store.load()['codes'].get(_hash(authorization_code))
        if not row or row['client_id'] != client.client_id or row['expires_at'] < time.time():
            return None
        return AuthorizationCode(code=authorization_code, **row)

    def _issue(self, data: dict, client_id: str, scopes: list[str], resource: str | None, subject: str | None) -> OAuthToken:
        access, refresh = secrets.token_urlsafe(40), secrets.token_urlsafe(40)
        now = int(time.time())
        common = {'client_id': client_id, 'scopes': scopes, 'resource': resource, 'subject': subject}
        data['access'][_hash(access)] = {**common, 'expires_at': now + ACCESS_TTL, 'refresh': _hash(refresh)}
        data['refresh'][_hash(refresh)] = {**common, 'expires_at': now + REFRESH_TTL}
        return OAuthToken(access_token=access, token_type='Bearer', expires_in=ACCESS_TTL, refresh_token=refresh, scope=' '.join(scopes))

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: AuthorizationCode) -> OAuthToken:
        with self.store.lock:
            data = self.store.load()
            if data['codes'].pop(_hash(authorization_code.code), None) is None:
                raise TokenError('invalid_grant', 'Authorization code already used or expired.')
            token = self._issue(data, client.client_id, authorization_code.scopes, authorization_code.resource, authorization_code.subject)
            self.store.save(data)
        return token

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str) -> RefreshToken | None:
        with self.store.lock:
            row = self.store.load()['refresh'].get(_hash(refresh_token))
        if not row or row['client_id'] != client.client_id or row['expires_at'] < time.time():
            return None
        return RefreshToken(token=refresh_token, **row)

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        with self.store.lock:
            data = self.store.load()
            if data['refresh'].pop(_hash(refresh_token.token), None) is None:
                raise TokenError('invalid_grant', 'Refresh token already used or expired.')
            old = _hash(refresh_token.token)
            data['access'] = {k: v for k, v in data['access'].items() if v.get('refresh') != old}
            token = self._issue(data, client.client_id, scopes or refresh_token.scopes, refresh_token.resource, refresh_token.subject)
            self.store.save(data)
        return token

    async def load_access_token(self, token: str) -> AccessToken | None:
        with self.store.lock:
            row = self.store.load()['access'].get(_hash(token))
        if not row or row['expires_at'] < time.time():
            return None
        return AccessToken(token=token, client_id=row['client_id'], scopes=row['scopes'], expires_at=row['expires_at'], resource=row.get('resource'), subject=row.get('subject'))

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        with self.store.lock:
            data = self.store.load()
            hashed = _hash(token.token)
            row = data['access'].pop(hashed, None)
            refresh = row.get('refresh') if row else hashed
            data['refresh'].pop(refresh, None)
            data['access'] = {k: v for k, v in data['access'].items() if v.get('refresh') != refresh}
            self.store.save(data)


_PROVIDER: GitHubSingleUserProvider | None = None


def provider() -> GitHubSingleUserProvider:
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = GitHubSingleUserProvider()
    return _PROVIDER


def fastmcp_options() -> dict:
    base = public_url()
    return {
        'auth_server_provider': provider(),
        'auth': AuthSettings(
            issuer_url=AnyHttpUrl(base),
            resource_server_url=AnyHttpUrl(base + '/mcp'),
            validate_token_resource=False,  # tokens are opaque and only this server issues them
            client_registration_options=ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE]),
            revocation_options=RevocationOptions(enabled=True),
            required_scopes=[SCOPE],
        ),
    }


def install_routes(mcp) -> None:
    @mcp.custom_route('/github/callback', methods=['GET'])
    async def github_callback(request: Request) -> Response:
        return await provider().github_callback(request)

    @mcp.custom_route('/healthz', methods=['GET'])
    async def healthz(request: Request) -> Response:
        return PlainTextResponse('ok')


def transport_security() -> TransportSecuritySettings:
    host = urlparse(public_url()).hostname
    return TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=[host, host + ':443'], allowed_origins=['https://claude.ai', 'https://claude.com'])
