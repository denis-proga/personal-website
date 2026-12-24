#!/usr/bin/env python3
"""Read-only public HTTP diagnostics. No credentials, writes, or response bodies in logs."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from html.parser import HTMLParser
import argparse
import json
import os
import ssl
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, HTTPSHandler, Request

SITE = "https://deniscodes.com"
API = "https://api.deniscodes.com"
TRANSIENT = {408, 500, 502, 503, 504}
MAX_BODY = 2 * 1024 * 1024


class ProbeError(Exception):
    def __init__(self, detail, retryable=False):
        super().__init__(detail)
        self.retryable = retryable


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@dataclass
class Reply:
    body: bytes
    headers: dict
    status: int = 200

    @property
    def media_type(self):
        return self.headers.get("content-type", "").split(";", 1)[0].strip().lower()


@dataclass
class Result:
    name: str
    ok: bool
    elapsed: float
    attempts: int
    detail: str


def fetch(url, timeout, headers=None, limit=MAX_BODY, prefix_only=False):
    request = Request(url, headers={
        "User-Agent": "DenisCodesHealth/1.0", "Accept": "*/*",
        **(headers or {}),
    }, method="GET")
    opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(limit if prefix_only else limit + 1)
            if not prefix_only and len(data) > limit:
                raise ProbeError("response exceeds diagnostic size limit")
            return Reply(data, {k.lower(): v for k, v in response.headers.items()}, response.status)
    except HTTPError as error:
        raise ProbeError(f"HTTP {error.code}", error.code in TRANSIENT) from None
    except (TimeoutError, ConnectionError):
        raise ProbeError("connection timeout or interruption", True) from None
    except URLError as error:
        if isinstance(error.reason, ssl.SSLCertVerificationError):
            raise ProbeError("TLS certificate verification failed") from None
        raise ProbeError("connection or DNS error", True) from None
    except OSError:
        raise ProbeError("connection interrupted", True) from None


def require(condition, message):
    if not condition:
        raise ProbeError(message)


def probe(name, read, validate, *, budget=45, delays=(2, 5), now=time.monotonic, sleep=time.sleep):
    start = now()
    count = 0
    detail = "deadline exceeded"
    for delay in (*delays, None):
        remaining = budget - (now() - start)
        if remaining <= 0:
            break
        count += 1
        try:
            reply = read(min(65, remaining))
            validate(reply)
            elapsed = now() - start
            return Result(name, True, elapsed, count,
                          "slow/recovered" if elapsed >= 20 or count > 1 else "available"), reply
        except ProbeError as error:
            detail = str(error)
            if not error.retryable or delay is None or now() - start + delay >= budget:
                break
            sleep(delay)
    return Result(name, False, now() - start, count, detail), None


class SiteHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.root = False
        self.entries = []
        self.assets = []
        self.admin_fields = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.root |= tag == "div" and attrs.get("id") == "root"
        if tag == "script" and attrs.get("type") == "module" and attrs.get("src"):
            self.entries.append(attrs["src"])
            self.assets.append((attrs["src"], "js"))
        if tag == "link" and attrs.get("href"):
            if attrs.get("rel") == "modulepreload":
                self.assets.append((attrs["href"], "js"))
            if attrs.get("rel") == "stylesheet":
                self.assets.append((attrs["href"], "css"))
        if tag == "input" and attrs.get("name"):
            self.admin_fields.add(attrs["name"])


def html(reply):
    require(reply.status == 200 and reply.media_type == "text/html", "expected HTML page")
    parser = SiteHTML()
    parser.feed(reply.body.decode("utf-8", errors="replace"))
    return parser


def validate_site(reply):
    page = html(reply)
    require(page.root and page.entries, "missing React root or entry module")


def validate_admin(reply):
    page = html(reply)
    require({"username", "password"} <= page.admin_fields, "admin login form missing")


def validate_asset(reply, kind):
    require(reply.status in (200, 206), "asset unavailable")
    if kind == "js":
        require(reply.media_type in {"application/javascript", "text/javascript", "application/ecmascript"},
                "JS asset has wrong content type")
    elif kind == "css":
        require(reply.media_type == "text/css", "CSS asset has wrong content type")
    elif kind == "glb":
        require(reply.body.startswith(b"glTF"), "3D model is not a binary glTF")
        return
    require(bool(reply.body) and not reply.body.lstrip().lower().startswith((b"<!doctype", b"<html")),
            "asset returned HTML or an empty body")


def validate_json(reply, expected, origin, private=False):
    require(reply.status == 200 and reply.media_type == "application/json", "expected JSON API response")
    require(reply.headers.get("access-control-allow-origin") == origin, "CORS origin mismatch")
    require(reply.headers.get("access-control-allow-credentials", "").lower() == "true",
            "credentialed CORS unavailable")
    if private:
        require("no-store" in reply.headers.get("cache-control", "").lower(), "missing no-store for revocable/live data")
    try:
        data = json.loads(reply.body)
    except (ValueError, UnicodeError):
        raise ProbeError("invalid JSON") from None
    require(expected(data), "unexpected JSON schema")


def list_of(data, keys):
    return isinstance(data, list) and all(isinstance(row, dict) and keys <= row.keys() for row in data)


def object_lists(data, fields):
    return isinstance(data, dict) and all(isinstance(data.get(key), list) for key in fields)


def resume_shape(data):
    return isinstance(data, dict) and (
        data.get("available") is False
        or (data.get("available") is True and data.get("language") == "en"
            and list_of(data.get("sections"), {"id", "heading", "entries", "layout", "column"}))
    )


def support_shape(data):
    return isinstance(data, dict) and (not data or (
        (isinstance(data.get("phone"), str) and bool(data["phone"]))
        or (isinstance(data.get("iban"), str) and bool(data["iban"]) and isinstance(data.get("beneficiary"), str))
    ))


def schedule_shape(data):
    # A healthy HTTP 200 from old deployed code is NOT a successful release.
    if not isinstance(data, dict) or data.get("scheduleRevision") != 2 or type(data.get("bookingPaused")) is not bool:
        return False
    try:
        now = datetime.fromisoformat(data["now"])
        if now.tzinfo is None:
            return False
        paused = now.astimezone(ZoneInfo("Europe/Madrid")).hour < 6
        days = data["days"]
        if not isinstance(days, list) or len(days) != 7:
            return False
        return (data["bookingPaused"] == paused
                and all(isinstance(d["starts"], list) and (not paused or not d["starts"])
                        and isinstance(d["busy"], list) for d in days))
    except (KeyError, TypeError, ValueError):
        return False


API_CHECKS = (
    ("stacks", "/api/stacks/", lambda d: list_of(d, {"id", "name", "icon"}), False),
    ("projects", "/api/projects/", lambda d: list_of(d, {"id", "slug", "stacks", "gallery"}), False),
    ("resume", "/api/resume/?lang=en", resume_shape, True),
    ("documents", "/api/documents/?lang=en", lambda d: list_of(d, {"id", "title", "type"}), True),
    ("support", "/api/support/?lang=en", support_shape, True),
    ("lessons", "/api/lessons/", lambda d: object_lists(d, ("directions", "slots", "reviews")), True),
    ("booking policy", "/api/it/schedule/?week=0", schedule_shape, True),
    ("IT", "/api/it/?lang=en", lambda d: object_lists(d, ("services", "cases", "slots", "reviews", "languages")), True),
)


def origin(url):
    parsed = urlsplit(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def site_checks(site):
    result, root = probe("front /", lambda t: fetch(site + "/", t), validate_site)
    results = [result]
    paths = ("/resume", "/documents", "/lessons", "/it")
    with ThreadPoolExecutor(max_workers=4) as pool:
        results.extend(pool.map(lambda p: probe("front " + p, lambda t: fetch(site + p, t), validate_site)[0], paths))
    if root is None:
        return results
    # Only inspect same-origin build assets from the page. A misconfigured
    # static host can return index.html with HTTP 200 instead of a missing chunk.
    tasks = []
    for path, kind in dict.fromkeys(html(root).assets):
        url = urljoin(site + "/", path)
        if origin(url) == site:
            tasks.append((url, kind))
    if not any(kind == "js" for _, kind in tasks):
        results.append(Result("front entry asset", False, 0, 0, "missing same-origin JS bundle"))
    tasks.append((site + "/models/skull.glb", "glb"))

    def asset_check(item):
        url, kind = item
        name = "asset " + kind + " " + urlsplit(url).path.rsplit("/", 1)[-1]
        return probe(name, lambda t: fetch(url, t, limit=512, prefix_only=True,
                     headers={"Range": "bytes=0-511"}),
                     lambda reply: validate_asset(reply, kind))[0]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results.extend(pool.map(asset_check, tasks))
    return results


def api_checks(api, site):
    def check(spec, warm=False):
        name, path, shape, private = spec
        return probe("API " + name,
                     lambda t: fetch(api + path, t, headers={"Accept": "application/json", "Origin": site}),
                     lambda r: validate_json(r, shape, site, private),
                     budget=110 if warm else 40, delays=(3, 7, 15, 30, 25) if warm else (2, 5))[0]

    # One cold-start request first; don't hammer a sleeping Render service with
    # every route at once. If it cannot wake, report a single upstream failure.
    first = check(API_CHECKS[0], warm=True)
    results = [first]
    if not first.ok:
        return results
    with ThreadPoolExecutor(max_workers=4) as pool:
        results.extend(pool.map(check, API_CHECKS[1:]))
    results.append(probe("API admin login", lambda t: fetch(api + "/admin/login/", t), validate_admin)[0])
    return results


def base_url(value):
    parsed = urlsplit(value)
    if (parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.username or parsed.password
            or not parsed.hostname or (parsed.scheme != "https" and
            not (parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1"}))):
        raise argparse.ArgumentTypeError("use an HTTPS origin or local HTTP origin")
    return value.rstrip("/")


def summarize(results):
    lines = ["| Check | Result | Time | Attempts | Detail |", "|---|---|---:|---:|---|"]
    for result in results:
        status = "PASS" if result.ok else "FAIL"
        print(f"{status:4} {result.name}: {result.detail} ({result.elapsed:.1f}s, {result.attempts} attempt(s))", flush=True)
        lines.append(f"| {result.name} | {status} | {result.elapsed:.1f}s | {result.attempts} | {result.detail} |")
    failures = sum(not r.ok for r in results)
    print(f"Result: {len(results) - failures}/{len(results)} passed", flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write("## Public service health\n\n" + "\n".join(lines) + "\n")
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=base_url, default=SITE)
    parser.add_argument("--api", type=base_url, default=API)
    options = parser.parse_args()
    with ThreadPoolExecutor(max_workers=2) as pool:
        frontend = pool.submit(site_checks, options.site)
        backend = pool.submit(api_checks, options.api, options.site)
        return summarize(frontend.result() + backend.result())


if __name__ == "__main__":
    raise SystemExit(main())
