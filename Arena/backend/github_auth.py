"""GitHub identity for the Arena's browser sessions."""

from base64 import urlsafe_b64encode
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from http.cookies import CookieError, SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


AUTHORIZE_URL = 'https://github.com/login/oauth/authorize'
TOKEN_URL = 'https://github.com/login/oauth/access_token'
PROFILE_URL = 'https://api.github.com/user'
FLOW_COOKIE = '__Secure-physlib_arena_oauth'
SESSION_COOKIE = '__Secure-physlib_arena_session'
FLOW_SECONDS = 10 * 60
SESSION_SECONDS = 7 * 24 * 60 * 60
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
LOGIN = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})')
# Keep the return destination on the Arena, including its goal and handbook deep links.
RETURN_HASH = re.compile(
    r'#(?:home|activity|workflow|goals|directions|submit|mine|mine/reviewer-keys|review|maintainer|about|propose|writer|technical|papers'
    r'|(?:question|goal|direction)/[a-z0-9-]{1,64}|paper/[A-Za-z0-9._-]{1,64}'
    r'|behaviour(?:/[A-Za-z0-9_-]{1,128})?'
    r'|(?:reviewing|handbooks)(?:/[A-Za-z0-9_-]{1,32}(?:%3A|:)[A-Za-z0-9_.-]{1,96})?)'
)
COOKIE_PATH = re.compile(r'/(?:[A-Za-z0-9_-]+/)*')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS oauth_flows (
    state_hash TEXT PRIMARY KEY,
    nonce_hash TEXT NOT NULL,
    verifier TEXT NOT NULL,
    return_hash TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS github_sessions (
    token_hash TEXT PRIMARY KEY,
    github_id TEXT NOT NULL,
    login TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
DROP TABLE IF EXISTS github_issue_tokens;
-- Everything here is keyed by GitHub login (votes, keys, maintainers), and GitHub lets people change
-- their login. So a login is bound to the GitHub account (its numeric id) that first signed in with it:
-- someone who later registers a login another account gave up can't sign in as them.
CREATE TABLE IF NOT EXISTS github_logins (
    login TEXT PRIMARY KEY COLLATE NOCASE,
    github_id TEXT NOT NULL
);
'''


class AuthError(ValueError):
    """The browser must start a new sign-in attempt."""


class ProviderError(AuthError):
    """GitHub did not verify the identity."""


@dataclass(frozen=True)
class GithubUser:
    id: str
    login: str


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def provider_json(request: Request) -> dict:
    try:
        with build_opener(NoRedirects()).open(request, timeout=8) as response:
            raw = response.read(65_537)
            if len(raw) > 65_536:
                raise ValueError('GitHub sign-in response is too large.')
            data = json.loads(raw)
    except (OSError, ValueError) as error:
        raise ProviderError('GitHub sign-in could not be verified. Please try again.') from error
    if not isinstance(data, dict):
        raise ProviderError('GitHub sign-in could not be verified. Please try again.')
    return data


def digest(token: str) -> str:
    return sha256(token.encode('ascii')).hexdigest()


def cookie_token(header: str | None, name: str) -> str | None:
    if not header or len(header) > 8192:
        return None
    try:
        item = SimpleCookie(header).get(name)
    except CookieError:
        return None
    return item.value if item and TOKEN.fullmatch(item.value) else None


class GithubAuth:
    def __init__(self, database: Path, client_id: str, client_secret: str, origin: str,
                 cookie_path: str, *, request=provider_json, clock=time.time):
        if not re.fullmatch(r'[A-Za-z0-9_]{5,128}', client_id) or not re.fullmatch(r'[A-Za-z0-9_-]{16,256}', client_secret):
            raise ValueError('Provide valid GitHub OAuth client credentials.')
        url = urlsplit(origin)
        if url.scheme != 'https' or not url.hostname or origin != f'https://{url.netloc}' or url.username is not None:
            raise ValueError('GitHub sign-in requires an HTTPS public origin.')
        if not COOKIE_PATH.fullmatch(cookie_path):
            raise ValueError('GitHub sign-in requires a cookie path ending in /.')
        fd = os.open(database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        self._database = database
        self._client_id = client_id
        self._client_secret = client_secret
        self._cookie_path = cookie_path
        self._callback = f'{origin}{cookie_path}auth/github/callback'
        self._request = request
        self._clock = clock
        with closing(self._connect()) as conn, conn:
            conn.executescript(SCHEMA)

    def last_sign_ins(self) -> dict[str, float | None]:
        """Everyone who has signed in (their login, as bound to their GitHub account), with when they last signed
        in if they still have a session that hasn't expired, else None."""
        conn = self._connect()
        try:
            seen = {login: None for (login,) in conn.execute("SELECT login FROM github_logins")}
            lower = {login.lower(): login for login in seen}
            for login, expires in conn.execute("SELECT login, MAX(expires_at) FROM github_sessions GROUP BY lower(login)"):
                seen[lower.get(login.lower(), login)] = expires - SESSION_SECONDS
            return seen
        finally:
            conn.close()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self._database)
        conn.execute('PRAGMA foreign_keys = ON')
        conn.execute('PRAGMA secure_delete = ON')
        conn.row_factory = sqlite3.Row
        return conn

    def _cookie(self, name: str, token: str, seconds: int) -> str:
        cookie = SimpleCookie()
        cookie[name] = token
        item = cookie[name]
        item['path'] = self._cookie_path
        item['max-age'] = seconds
        item['httponly'] = True
        item['secure'] = True
        item['samesite'] = 'Lax'
        return item.OutputString()

    def clear_flow_cookie(self) -> str:
        return self._cookie(FLOW_COOKIE, '', 0)

    def start(self, return_hash: str = '') -> tuple[str, str]:
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        challenge = urlsafe_b64encode(sha256(verifier.encode('ascii')).digest()).rstrip(b'=').decode('ascii')
        destination = return_hash if RETURN_HASH.fullmatch(return_hash) else ''
        now = int(self._clock())
        with closing(self._connect()) as conn, conn:
            conn.execute('DELETE FROM oauth_flows WHERE expires_at <= ?', (now,))
            conn.execute('INSERT INTO oauth_flows VALUES (?, ?, ?, ?, ?)',
                         (digest(state), digest(nonce), verifier, destination, now + FLOW_SECONDS))
        query = urlencode({'client_id': self._client_id, 'redirect_uri': self._callback, 'scope': '',
                           'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256'})
        return f'{AUTHORIZE_URL}?{query}', self._cookie(FLOW_COOKIE, nonce, FLOW_SECONDS)

    def _consume(self, cookie_header: str | None, state: str) -> sqlite3.Row:
        nonce = cookie_token(cookie_header, FLOW_COOKIE)
        if not nonce or not TOKEN.fullmatch(state):
            raise AuthError('This sign-in attempt is invalid or expired. Please start again.')
        parameters = (digest(state), digest(nonce), int(self._clock()))
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            flow = conn.execute('''
                SELECT * FROM oauth_flows WHERE state_hash = ? AND nonce_hash = ? AND expires_at > ?
            ''', parameters).fetchone()
            if not flow:
                raise AuthError('This sign-in attempt is invalid or expired. Please start again.')
            conn.execute('DELETE FROM oauth_flows WHERE state_hash = ?', (parameters[0],))
        return flow

    def _github_user(self, code: str, verifier: str) -> GithubUser:
        """Exchange the code for a token, read who signed in, and forget the token."""
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', code):
            raise AuthError('GitHub sign-in did not complete. Please try again.')
        data = urlencode({'client_id': self._client_id, 'client_secret': self._client_secret,
                          'code': code, 'redirect_uri': self._callback, 'code_verifier': verifier})
        token_response = self._request(Request(TOKEN_URL, data=data.encode('ascii'),
                                              headers={'Accept': 'application/json'}))
        token = token_response.get('access_token')
        if not isinstance(token, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,512}', token):
            raise ProviderError('GitHub sign-in could not be verified. Please try again.')
        profile = self._request(Request(PROFILE_URL, headers={
            'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json',
            'User-Agent': 'Physlib-Arena',
        }))
        github_id, login = profile.get('id'), profile.get('login')
        if type(github_id) is not int or not 0 < github_id < 10**20 or not isinstance(login, str) or not LOGIN.fullmatch(login):
            raise ProviderError('GitHub did not return a valid account. Please try again.')
        return GithubUser(str(github_id), login)

    def complete(self, cookie_header: str | None, state: str, code: str) -> tuple[str, str]:
        flow = self._consume(cookie_header, state)
        now = int(self._clock())
        user = self._github_user(code, flow['verifier'])
        token = secrets.token_urlsafe(32)
        previous = cookie_token(cookie_header, SESSION_COOKIE)
        with closing(self._connect()) as conn, conn:
            bound = conn.execute('SELECT github_id FROM github_logins WHERE login = ?', (user.login,)).fetchone()
            if bound and bound['github_id'] != user.id:
                raise AuthError(f'The GitHub login {user.login} belonged to a different GitHub account when it was '
                                'first used here. Ask a maintainer to look at it.')
            conn.execute('INSERT OR IGNORE INTO github_logins VALUES (?, ?)', (user.login, user.id))
            conn.execute('DELETE FROM github_sessions WHERE expires_at <= ?', (now,))
            if previous:
                conn.execute('DELETE FROM github_sessions WHERE token_hash = ?', (digest(previous),))
            conn.execute('INSERT INTO github_sessions VALUES (?, ?, ?, ?)',
                         (digest(token), user.id, user.login, now + SESSION_SECONDS))
        return self._cookie_path + flow['return_hash'], self._cookie(SESSION_COOKIE, token, SESSION_SECONDS)

    def user(self, cookie_header: str | None) -> GithubUser | None:
        token = cookie_token(cookie_header, SESSION_COOKIE)
        if not token:
            return None
        with closing(self._connect()) as conn:
            row = conn.execute('''
                SELECT github_id, login FROM github_sessions WHERE token_hash = ? AND expires_at > ?
            ''', (digest(token), int(self._clock()))).fetchone()
        return GithubUser(row['github_id'], row['login']) if row else None

    def logout_everywhere(self, login: str) -> str:
        """End every session of `login`, on every device (deleting their account); clears this cookie."""
        with closing(self._connect()) as conn, conn:
            conn.execute('DELETE FROM github_sessions WHERE login = ?', (login,))
            conn.execute('DELETE FROM github_logins WHERE login = ?', (login,))
        return self._cookie(SESSION_COOKIE, '', 0)

    def logout(self, cookie_header: str | None) -> str:
        token = cookie_token(cookie_header, SESSION_COOKIE)
        if token:
            with closing(self._connect()) as conn, conn:
                conn.execute('DELETE FROM github_sessions WHERE token_hash = ?', (digest(token),))
        return self._cookie(SESSION_COOKIE, '', 0)
