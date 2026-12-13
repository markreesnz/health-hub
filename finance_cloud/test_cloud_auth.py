"""End-to-end test of the cloud connector's sign-in, with GitHub mocked.

Run from the repository root:  python -m pytest finance_cloud/test_cloud_auth.py
"""
import base64
import hashlib
import importlib
import json
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
CLAUDE_CB = 'https://claude.ai/api/mcp/auth_callback'
BASE = 'https://fin.example'


def github_mock(login, user_id=42):
    def handler(request):
        if request.url.host == 'github.com':
            return httpx.Response(200, json={'access_token': 'gh-token'})
        assert request.headers['authorization'] == 'Bearer gh-token'
        return httpx.Response(200, json={'login': login, 'id': user_id})
    return httpx.MockTransport(handler)


@pytest.fixture()
def app_env(tmp_path, monkeypatch):
    monkeypatch.setenv('PUBLIC_URL', BASE)
    monkeypatch.setenv('GITHUB_CLIENT_ID', 'cid')
    monkeypatch.setenv('GITHUB_CLIENT_SECRET', 'csecret')
    monkeypatch.setenv('ALLOWED_GITHUB_LOGIN', 'MarkReesNZ')
    monkeypatch.setenv('ALLOWED_GITHUB_ID', '42')
    monkeypatch.setenv('AUTH_STATE_FILE', str(tmp_path / 'auth' / 'state.json'))
    monkeypatch.setenv('FINANCE_AUTH', 'oauth')
    monkeypatch.setenv('FINANCE_READ_ONLY', '1')
    monkeypatch.setenv('FINANCE_PLANNING_DIR', str(tmp_path / 'planning'))
    (tmp_path / 'connection.json').write_text(json.dumps({'finance_url': 'http://127.0.0.1:9', 'jobs_dir': str(tmp_path / 'jobs')}))
    monkeypatch.setenv('FINANCE_CONFIG', str(tmp_path / 'connection.json'))
    for path in (ROOT / 'finance_connector' / 'server', ROOT / 'finance_cloud'):
        monkeypatch.syspath_prepend(str(path))
    for name in ('server', 'cloud_auth'):
        sys.modules.pop(name, None)
    server = importlib.import_module('server')
    cloud_auth = sys.modules['cloud_auth']
    server.mcp.settings.stateless_http = True
    server.mcp.settings.json_response = True
    server.mcp.settings.transport_security = cloud_auth.transport_security()
    return server, cloud_auth, monkeypatch


def sign_in(client, cloud_auth, monkeypatch, login='markreesnz', user_id=42):
    reg = client.post('/register', json={'redirect_uris': [CLAUDE_CB], 'token_endpoint_auth_method': 'none', 'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code'], 'client_name': 'Claude'})
    assert reg.status_code == 201, reg.text
    client_id = reg.json()['client_id']
    verifier = 'v' * 64
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
    auth = client.get('/authorize', params={'response_type': 'code', 'client_id': client_id, 'redirect_uri': CLAUDE_CB, 'code_challenge': challenge, 'code_challenge_method': 'S256', 'state': 'claude-state'}, follow_redirects=False)
    assert auth.status_code == 302, auth.text
    gh = urlparse(auth.headers['location'])
    assert gh.netloc == 'github.com'
    pending = parse_qs(gh.query)['state'][0]
    real_client = httpx.AsyncClient
    monkeypatch.setattr(cloud_auth.httpx, 'AsyncClient', lambda **kw: real_client(transport=github_mock(login, user_id), **kw))
    back = client.get('/github/callback', params={'state': pending, 'code': 'gh-code'}, follow_redirects=False)
    assert back.status_code == 302
    query = parse_qs(urlparse(back.headers['location']).query)
    assert query['state'] == ['claude-state']
    return client_id, verifier, query


def test_register_rejects_other_redirects(app_env):
    server, _, _ = app_env
    with TestClient(server.mcp.streamable_http_app(), base_url=BASE) as client:
        bad = client.post('/register', json={'redirect_uris': ['https://evil.example/cb'], 'token_endpoint_auth_method': 'none'})
        assert bad.status_code == 400


def test_full_flow_tokens_and_mcp(app_env):
    server, cloud_auth, monkeypatch = app_env
    with TestClient(server.mcp.streamable_http_app(), base_url=BASE) as client:
        assert client.get('/healthz').text == 'ok'
        assert client.get('/.well-known/oauth-authorization-server').status_code == 200
        unauth = client.post('/mcp', json={'jsonrpc': '2.0', 'id': 1, 'method': 'tools/list'}, headers={'Accept': 'application/json, text/event-stream'})
        assert unauth.status_code == 401
        client_id, verifier, query = sign_in(client, cloud_auth, monkeypatch)
        token = client.post('/token', data={'grant_type': 'authorization_code', 'code': query['code'][0], 'redirect_uri': CLAUDE_CB, 'client_id': client_id, 'code_verifier': verifier})
        assert token.status_code == 200, token.text
        tokens = token.json()
        # The code is single use.
        again = client.post('/token', data={'grant_type': 'authorization_code', 'code': query['code'][0], 'redirect_uri': CLAUDE_CB, 'client_id': client_id, 'code_verifier': verifier})
        assert again.status_code == 400
        headers = {'Authorization': 'Bearer ' + tokens['access_token'], 'Accept': 'application/json, text/event-stream'}
        init = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18', 'capabilities': {}, 'clientInfo': {'name': 't', 'version': '1'}}})
        assert init.status_code == 200, init.text
        listed = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'})
        names = {t['name'] for t in listed.json()['result']['tools']}
        assert {'finance_overview', 'finance_apply_edit', 'finance_start_refresh'} <= names
        # Shadow mode refuses saved edits.
        saved = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'finance_save_planning_file', 'arguments': {'name': 'x.md', 'content': 'hi'}}})
        assert 'shadow mode' in saved.text
        # Refresh tokens rotate; the old one stops working, and so does the old access token.
        refreshed = client.post('/token', data={'grant_type': 'refresh_token', 'refresh_token': tokens['refresh_token'], 'client_id': client_id})
        assert refreshed.status_code == 200, refreshed.text
        reused = client.post('/token', data={'grant_type': 'refresh_token', 'refresh_token': tokens['refresh_token'], 'client_id': client_id})
        assert reused.status_code == 400
        old = client.post('/mcp', headers=headers, json={'jsonrpc': '2.0', 'id': 4, 'method': 'tools/list'})
        assert old.status_code == 401
        # Nothing secret is stored in plain text.
        stored = Path(os.environ['AUTH_STATE_FILE']).read_text()
        assert tokens['access_token'] not in stored and refreshed.json()['refresh_token'] not in stored


def test_other_github_account_is_refused(app_env):
    server, cloud_auth, monkeypatch = app_env
    with TestClient(server.mcp.streamable_http_app(), base_url=BASE) as client:
        _, _, query = sign_in(client, cloud_auth, monkeypatch, login='someone-else', user_id=7)
        assert query.get('error') == ['access_denied'] and 'code' not in query


def test_right_login_wrong_id_is_refused(app_env):
    server, cloud_auth, monkeypatch = app_env
    with TestClient(server.mcp.streamable_http_app(), base_url=BASE) as client:
        _, _, query = sign_in(client, cloud_auth, monkeypatch, login='markreesnz', user_id=999)
        assert query.get('error') == ['access_denied']
