"""The few GitHub REST calls the archive needs. Standard library only."""
import json
import time
import urllib.error
import urllib.parse
import urllib.request


def temporary(error):
    """A timeout, a broken connection or a fault on GitHub's side. Trying again can help."""
    return not isinstance(error, urllib.error.HTTPError) or error.code >= 500


class GitHub:
    def __init__(self, repo, token):
        self.repo, self.token = repo, token

    def call(self, method, path, body=None, *, base="https://api.github.com", content_type="application/json"):
        data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
        req = urllib.request.Request(
            f"{base}/repos/{self.repo}{path}",
            data=data,
            method=method,
            headers={
                "Authorization": f"Bearer {self.token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": content_type,
                "User-Agent": "radar-archive/1.0",
            },
        )
        # Only reading is safe to repeat: a write that timed out may have worked.
        tries = 3 if method == "GET" else 1
        for left in reversed(range(tries)):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    raw = r.read()
                return json.loads(raw) if raw else None
            except OSError as e:  # HTTPError, URLError and timeouts are OSError
                if not left or not temporary(e):
                    raise
                time.sleep(5)

    def release(self, day, create=False):
        """The release of one day, or None."""
        tag = f"radar-{day}"
        try:
            return self.call("GET", f"/releases/tags/{tag}")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
        if not create:
            return None
        return self.call("POST", "/releases", {
            "tag_name": tag,
            "name": f"Radar {day}",
            "body": "Original radar images. Source: Israel Meteorological Service (ims.gov.il). "
                    "The IMS is not responsible for this information and is not a party to its publication.",
            "make_latest": "false",
        })

    def assets(self, release_id):
        out, page = [], 1
        while True:
            batch = self.call("GET", f"/releases/{release_id}/assets?per_page=100&page={page}")
            out += batch
            if len(batch) < 100:
                return out
            page += 1

    def delete_asset(self, asset_id):
        self.call("DELETE", f"/releases/assets/{asset_id}")

    def upload(self, release_id, name, label, data):
        query = urllib.parse.urlencode({"name": name, "label": label})
        kind = {"png": "image/png", "txt": "text/plain"}.get(name.rsplit(".", 1)[-1], "image/gif")
        self.call("POST", f"/releases/{release_id}/assets?{query}", data,
                  base="https://uploads.github.com", content_type=kind)

    def open_issues(self, label):
        return self.call("GET", f"/issues?state=open&labels={label}&per_page=100")

    def open_issue(self, title, body, label):
        self.call("POST", "/issues", {"title": title, "body": body, "labels": [label]})

    def close_issue(self, number, comment):
        self.call("POST", f"/issues/{number}/comments", {"body": comment})
        self.call("PATCH", f"/issues/{number}", {"state": "closed"})
