"""Getting a job posting's text from its link, for the odds check.

Most internship postings live on a handful of hiring systems with public,
read-only APIs that return the description cleanly:

    Greenhouse   boards.greenhouse.io/<board>/jobs/<id>, or any link with ?gh_jid=<id>
    Lever        jobs.lever.co/<company>/<id>
    Ashby        jobs.ashbyhq.com/<org>/<id>
    Workday      <tenant>.wd5.myworkdayjobs.com/<site>/job/...

Anything else is read from the page itself: the JobPosting data many job pages
embed for search engines, or failing that the page's visible text. Simplify's
links redirect to the company's own posting, so they're simply followed.

Only public web addresses are fetched (never this computer or your home
network), the download is capped, and nothing is sent but the request itself.
"""

from __future__ import annotations

import html
import http.client
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

MAX_BYTES = 10_000_000
MAX_TEXT = 16_000
MIN_TEXT = 400       # shorter than this, the page didn't really include the posting
TIMEOUT = 15.0
MAX_REDIRECTS = 10
USER_AGENT = "Mozilla/5.0 (compatible; InternshipShowcase/1.0)"

# Tests serve pages from this computer; the app itself never fetches private addresses.
ALLOW_PRIVATE = False


class PostingError(Exception):
    """The posting couldn't be fetched or read; the message says why, in words."""


# ------------------------------------------------------------------ links

def simplify_links(url: str) -> Dict[str, Optional[str]]:
    """The links to show for an application's saved URL.

    Simplify's export gives a click-through link (simplify.jobs/jobs/click/<id>)
    that redirects to the company's posting; the same id opens the job on
    Simplify itself (simplify.jobs/p/<id>)."""
    if not is_link(url):
        return {"simplify": None, "posting": None}
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in ("simplify.jobs", "www.simplify.jobs"):
        click = re.match(r"^/jobs/click/([0-9a-f-]{36})", parsed.path)
        if click:
            return {"simplify": f"https://simplify.jobs/p/{click.group(1)}", "posting": url}
        if parsed.path.startswith("/p/"):
            return {"simplify": url, "posting": None}
    return {"simplify": None, "posting": url}


def is_link(value: Any) -> bool:
    """A real web address (Simplify writes "N/A" when a job has none)."""
    if not isinstance(value, str) or not re.match(r"^https?://[^\s/]+", value.strip(), re.I):
        return False
    try:
        urllib.parse.urlparse(value.strip()).port
    except ValueError:                      # such as http://[::1/ or a port over 65535
        return False
    return True


# ------------------------------------------------------------------ fetching

_NAT64 = ipaddress.ip_network("64:ff9b::/96")   # IPv4 addresses as seen from IPv6-only networks


def is_public(text: str) -> bool:
    """Whether an IP address is on the open internet. An IPv4 address wrapped
    in an IPv6 one is judged by the address inside."""
    address = ipaddress.ip_address(text.split("%")[0])
    if address.version == 6:
        if address.ipv4_mapped:
            address = address.ipv4_mapped
        elif address in _NAT64:
            address = ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        elif address.is_site_local:
            return False
    return address.is_global and not address.is_multicast


def _addresses(host: str, port: int) -> List[str]:
    """The host's IP addresses, or PostingError if any of them isn't public."""
    try:
        found = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (socket.gaierror, UnicodeError) as exc:
        raise PostingError(f"couldn't find {host}. Check the link") from exc
    if not ALLOW_PRIVATE and not all(is_public(address) for address in found):
        raise PostingError("only public job pages can be fetched, not addresses on this computer or your network")
    return found


def _check_link(url: str) -> None:
    try:
        parsed = urllib.parse.urlparse(url)
        parsed.port                         # raises ValueError if it isn't a real port
    except ValueError as exc:
        raise PostingError("that link isn't a valid web address") from exc
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise PostingError("that isn't a web link. It should start with https://")


def _connect(address, timeout=TIMEOUT, source_address=None, **_):
    """Look the host up once, check it, and connect to that same address.
    Checking first and letting the connection look it up again would let a
    site answer with a public address, then a private one."""
    host, port = address
    error: Optional[OSError] = None
    for ip in _addresses(host, port):
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError as exc:
            error = exc
    raise error or OSError(f"no address for {host}")


class _Http(http.client.HTTPConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _Https(http.client.HTTPSConnection):
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _connect


class _HttpHandler(urllib.request.HTTPHandler):
    def http_open(self, req):  # type: ignore[override]
        return self.do_open(_Http, req)


class _HttpsHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):  # type: ignore[override]
        return self.do_open(_Https, req)


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        _check_link(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


# Always connects directly: through a proxy, the proxy would do the looking up, unchecked.
_opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _HttpHandler, _HttpsHandler, _SafeRedirects)


def _get(url: str, *, accept: str = "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8") -> tuple[str, str]:
    """(final URL, body text)."""
    _check_link(url)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept,
                                                   "Accept-Language": "en-US,en;q=0.8"})
    try:
        with _opener.open(request, timeout=TIMEOUT) as response:
            data = response.read(MAX_BYTES + 1)
            charset = response.headers.get_content_charset() or "utf-8"
            final = response.geturl()
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code in (401, 403):
            raise PostingError("that site doesn't let apps read its pages. Open it and paste the description instead") from exc
        if exc.code in (404, 410):
            raise PostingError("that posting is gone. It has probably closed") from exc
        raise PostingError(f"that site didn't send the posting (error {exc.code}). "
                           "Open it and paste the description instead") from exc
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise PostingError("couldn't reach that site. Check the link and your connection") from exc
    if len(data) > MAX_BYTES:
        raise PostingError("that page is too large to read")
    try:
        return final, data.decode(charset, errors="replace")
    except LookupError:                     # a character set that doesn't exist
        return final, data.decode("utf-8", errors="replace")


def _get_json(url: str) -> Any:
    _, body = _get(url, accept="application/json")
    try:
        return json.loads(body)
    except ValueError as exc:
        raise PostingError("the hiring site's answer wasn't readable") from exc


# ------------------------------------------------------------------ text

_BLOCK = re.compile(r"(?i)<\s*(br|/p|/div|/li|/h[1-6]|/tr|/section|/article|/ul|/ol)\b[^>]*>")


def html_to_text(markup: str) -> str:
    """Readable text from HTML: paragraphs and list items on their own lines."""
    markup = re.sub(r"(?is)<(script|style|noscript|svg|template)\b[^>]*>.*?</\1\s*>", " ", markup)
    markup = re.sub(r"(?is)<!--.*?-->", " ", markup)
    markup = re.sub(r"(?i)<\s*li\b[^>]*>", "\n- ", markup)
    markup = _BLOCK.sub("\n", markup)
    text = html.unescape(re.sub(r"(?s)<[^>]+>", " ", markup))
    lines = [re.sub(r"[ \t ]+", " ", line).strip() for line in text.splitlines()]
    out, blank = [], False
    for line in lines:
        if not line or line == "-":
            blank = bool(out)
            continue
        if blank and not line.startswith("- "):   # list items stay together, under their heading
            out.append("")
        out.append(line)
        blank = False
    return "\n".join(out).strip()


def _result(text: str, title: str, company: str, url: str, source: str) -> Dict[str, Any]:
    text = text.strip()
    if len(text) < MIN_TEXT:
        raise PostingError("that page didn't include the posting's text (it may load it later with JavaScript). "
                           "Open it and paste the description instead")
    return {"text": text[:MAX_TEXT], "title": html.unescape(title or "").strip(),
            "company": html.unescape(company or "").strip(), "url": url, "source": source}


# ------------------------------------------------------------------ hiring systems

def _greenhouse(board: str, job_id: str, url: str) -> Dict[str, Any]:
    data = _get_json(f"https://boards-api.greenhouse.io/v1/boards/{urllib.parse.quote(board)}/jobs/{job_id}")
    text = html_to_text(html.unescape(data.get("content") or ""))
    return _result(text, data.get("title", ""), data.get("company_name", ""), url, "Greenhouse")


def _lever(company: str, job_id: str, url: str) -> Dict[str, Any]:
    data = _get_json(f"https://api.lever.co/v0/postings/{urllib.parse.quote(company)}/{job_id}")
    parts = [data.get("descriptionPlain") or html_to_text(data.get("description") or "")]
    for section in data.get("lists") or []:
        parts.append(f"{section.get('text', '')}\n{html_to_text(section.get('content') or '')}")
    parts.append(data.get("additionalPlain") or "")
    return _result("\n\n".join(p for p in parts if p), data.get("text", ""), company, url, "Lever")


def _ashby(org: str, job_id: str, url: str) -> Dict[str, Any]:
    data = _get_json(f"https://api.ashbyhq.com/posting-api/job-board/{urllib.parse.quote(org)}")
    for job in data.get("jobs") or []:
        if str(job.get("id", "")).lower() == job_id.lower() or job_id in str(job.get("jobUrl", "")):
            text = job.get("descriptionPlain") or html_to_text(job.get("descriptionHtml") or "")
            return _result(text, job.get("title", ""), org, url, "Ashby")
    raise PostingError("that posting isn't listed anymore. It may have closed")


def _workday(parsed: urllib.parse.ParseResult, url: str) -> Optional[Dict[str, Any]]:
    tenant = (parsed.hostname or "").split(".")[0]
    parts = [p for p in parsed.path.split("/") if p]
    if parts and re.fullmatch(r"[a-z]{2}-[A-Z]{2}", parts[0]):
        parts = parts[1:]                       # a language prefix like en-US
    if len(parts) < 3 or "job" not in parts[1:]:
        return None
    site = parts[0]
    rest = "/".join(parts[parts.index("job", 1):])
    data = _get_json(f"https://{parsed.hostname}/wday/cxs/{tenant}/{site}/{rest}")
    info = data.get("jobPostingInfo") or {}
    company = (data.get("hiringOrganization") or {}).get("name", "")
    return _result(html_to_text(info.get("jobDescription") or ""), info.get("title", ""), company, url, "Workday")


def _from_known_system(url: str) -> Optional[Dict[str, Any]]:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    path = [p for p in parsed.path.split("/") if p]
    query = urllib.parse.parse_qs(parsed.query)

    if host.endswith("greenhouse.io"):
        if "token" in query and "for" in query:
            return _greenhouse(query["for"][0], query["token"][0], url)
        if len(path) >= 3 and path[1] == "jobs" and path[2].isdigit():
            return _greenhouse(path[0], path[2], url)
    if "gh_jid" in query and query["gh_jid"][0].isdigit():
        # A company's own careers site showing a Greenhouse job: the board is
        # usually the company's name in its domain (careers.roblox.com -> roblox).
        labels = [label for label in host.split(".") if label not in ("www", "careers", "jobs", "boards")]
        board = query.get("for", [labels[0] if labels else ""])[0]
        if board:
            try:
                return _greenhouse(board, query["gh_jid"][0], url)
            except PostingError:
                return None                     # not that board; read the page instead
    if host == "jobs.lever.co" and len(path) >= 2:
        return _lever(path[0], path[1], url)
    if host == "jobs.ashbyhq.com" and len(path) >= 2:
        return _ashby(path[0], path[1], url)
    if host.endswith(".myworkdayjobs.com"):
        try:
            found = _workday(parsed, url)
        except PostingError:
            found = None
        if not found:
            # Workday pages fill in the posting with JavaScript, and its API
            # often turns apps away, so there's nothing else to read.
            raise PostingError("Workday doesn't let apps read its postings. Open it and paste the description instead")
        return found
    return None


# ------------------------------------------------------------------ any page

def _job_posting_data(page: str) -> Optional[Dict[str, Any]]:
    """The schema.org JobPosting a page embeds for search engines, if any."""
    for block in re.findall(r'(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            item = stack.pop()
            if isinstance(item, dict):
                kind = item.get("@type")
                if kind == "JobPosting" or (isinstance(kind, list) and "JobPosting" in kind):
                    return item
                stack.extend(v for v in item.get("@graph", []) if isinstance(v, dict))
    return None


def _meta(page: str, name: str) -> str:
    match = re.search(rf'(?is)<meta[^>]+(?:property|name)=["\']{name}["\'][^>]*content=["\']([^"\']*)', page)
    return html.unescape(match.group(1)) if match else ""


def _from_page(url: str) -> Dict[str, Any]:
    final, page = _get(url)
    known = _from_known_system(final) if final != url else None
    if known:
        return known
    posting = _job_posting_data(page)
    if posting and posting.get("description"):
        org = posting.get("hiringOrganization")
        company = org.get("name", "") if isinstance(org, dict) else str(org or "")
        return _result(html_to_text(str(posting["description"])), str(posting.get("title", "")), company, final, "the page")
    title_match = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    title = _meta(page, "og:title") or (title_match.group(1) if title_match else "")
    main = re.search(r"(?is)<(main|article)\b[^>]*>(.*)</\1>", page)
    body = main.group(2) if main else page
    body = re.sub(r"(?is)<(nav|header|footer)\b[^>]*>.*?</\1\s*>", " ", body)
    return _result(html_to_text(body), title, _meta(page, "og:site_name"), final, "the page")


def fetch(url: str) -> Dict[str, Any]:
    """The posting at ``url``: its text, plus a title and company when the site says."""
    url = (url or "").strip()
    if not is_link(url):
        raise PostingError("that isn't a web link. It should start with https://")
    return _from_known_system(url) or _from_page(url)
