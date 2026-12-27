"""Talks to web servers."""
import json, urllib.error, urllib.request

TOOL = True


class Answer(str):
    """The body as text; .status, .ok, .headers, .content (bytes), .text and .json()."""
    text = property(str)
    ok = property(lambda self: self.status < 400)

    def json(self):
        return json.loads(self)


def http(url, data=None, headers=None, method=None, timeout=60):
    """Request a URL; data may be bytes, text or something to send as JSON."""
    headers = {"User-Agent": "monolith", **(headers or {})}
    if data is not None and not isinstance(data, (bytes, str)):
        data = json.dumps(data)
        headers.setdefault("Content-Type", "application/json")
    data = data.encode() if isinstance(data, str) else data
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, data, headers, method=method), timeout=timeout)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        body = response.read()
        answer = Answer(body.decode(response.headers.get_content_charset() or "utf-8", "replace"))
        answer.status, answer.headers, answer.content = response.status, dict(response.headers), body
    return answer
