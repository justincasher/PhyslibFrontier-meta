"""A small client for the Core server's Gerrit REST API."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request


class GerritError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Gerrit:
    def __init__(self, url: str, user: str, password: str):
        self.url = url.rstrip("/") + "/"
        token = base64.b64encode(f"{user}:{password}".encode()).decode()
        self._auth = f"Basic {token}"

    def _request(self, method: str, path: str, body: object = None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + "a/" + path, data=data, method=method)
        request.add_header("Authorization", self._auth)
        if data is not None:
            request.add_header("Content-Type", "application/json; charset=UTF-8")
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:500]
            raise GerritError(f"{method} {path}: HTTP {error.code}: {detail}", error.code) from None
        except urllib.error.URLError as error:
            raise GerritError(f"{method} {path}: {error.reason}") from None
        # Gerrit prefixes JSON with )]}' to stop it being run as a script.
        text = text.removeprefix(")]}'")
        return json.loads(text) if text.strip() else None

    def get(self, path: str):
        return self._request("GET", path)

    def post(self, path: str, body: object):
        return self._request("POST", path, body)

    def project_url(self, project: str) -> str:
        """Anonymous git URL of a project. Code on the Core server is public."""
        return self.url + urllib.parse.quote(project)

    def query(self, query: str, options: tuple[str, ...] = (), limit: int = 200) -> list[dict]:
        params = [("q", query), *(("o", option) for option in options), ("n", str(limit))]
        return self.get("changes/?" + urllib.parse.urlencode(params)) or []

    def open_changes(self, project: str, branch: str) -> list[dict]:
        """Open changes that are ready for review, oldest first, with their messages."""
        query = f"status:open project:{project} branch:{branch} -is:wip -is:private"
        params = [("q", query), ("o", "CURRENT_REVISION"), ("o", "CURRENT_COMMIT"), ("o", "DETAILED_ACCOUNTS"),
                  ("o", "MESSAGES"), ("n", "100")]
        changes = self.get("changes/?" + urllib.parse.urlencode(params)) or []
        return sorted(changes, key=lambda change: change["updated"])

    def group_members(self, group: str) -> list[dict]:
        """The accounts in a Gerrit group, with those of the groups in it; empty if this account can't
        see the group."""
        try:
            return self.get(f"groups/{urllib.parse.quote(group, safe='')}/members/?recursive") or []
        except GerritError as error:
            if error.status in (403, 404):
                return []
            raise

    @staticmethod
    def change_id(change: dict) -> str:
        return urllib.parse.quote(f"{change['project']}~{change['_number']}", safe="")

    def post_review(self, change: dict, revision: str, review: dict) -> None:
        self.post(f"changes/{self.change_id(change)}/revisions/{revision}/review", review)

    def stale_changes(self, project: str, branch: str, days: int) -> list[dict]:
        """Open changes with no activity (patch set, vote or comment) for `days` days."""
        query = f"status:open project:{project} branch:{branch} age:{days}d"
        params = [("q", query), ("o", "CURRENT_REVISION"), ("n", "100")]
        return self.get("changes/?" + urllib.parse.urlencode(params)) or []

    def abandon(self, change: dict, message: str) -> None:
        self.post(f"changes/{self.change_id(change)}/abandon", {"message": message})

    def note(self, change: dict, revision: str, tag: str, message: str) -> None:
        """A message on the change for its log, emailing no one."""
        self.post_review(change, revision, {"message": message, "tag": tag, "notify": "NONE"})

    def submit_if_ready(self, change: dict) -> bool:
        info = self.get(f"changes/{self.change_id(change)}?o=SUBMITTABLE")
        if not info.get("submittable"):
            return False
        self.post(f"changes/{self.change_id(change)}/submit", {})
        return True
