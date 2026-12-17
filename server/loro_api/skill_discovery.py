"""Find skills made by others (C-99): search several public sources, show a card with a local analysis, and turn the
chosen one into a skill proposal. Nothing is installed here: the proposal goes through the owner's approval.

Sources (checked 2026-12-13): claudeskills.info (`/api/v1/search?q=`: description, category, stars of the repository and the
exact folder of the skill) and GitHub repository search by topic. skills.sh was tried and left out: its official API needs a
Vercel token and its `robots.txt` asks programs to stay out of `/api/`. The card of a skill adds the health of its repository
(licence, last update, forks, archived, fork) from `api.github.com/repos/{owner}/{repo}`. Every network call goes through
`fetch`, so tests run on saved answers.
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from . import i18n
from .skills import parse_front_matter

MAX_BYTES = 200_000
TIMEOUT = 10
ALLOWED_RAW_HOSTS = {"raw.githubusercontent.com"}
_REPO = re.compile(r"^[A-Za-z0-9_.-]+$")
_UA = {"User-Agent": "loro-skill-search"}

Fetch = Callable[[str], str]


class DiscoveryError(ValueError):
    pass


def default_fetch(url: str) -> str:
    request = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310 - https, hosts checked by callers
        return str(response.read(MAX_BYTES + 1).decode("utf-8", errors="replace"))


def _github_raw(tree_url: str) -> str:
    """`https://github.com/o/r/tree/HEAD/path` -> the raw SKILL.md of that folder."""
    match = re.match(r"https://github\.com/([^/]+)/([^/]+)/tree/([^/]+)/(.+)$", tree_url)
    if not match:
        return ""
    owner, repo, ref, path = match.groups()
    return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{path.rstrip('/')}/SKILL.md"


def _claudeskills(query: str, fetch: Fetch) -> list[dict[str, Any]]:
    data = json.loads(fetch("https://claudeskills.info/api/v1/search?" + urllib.parse.urlencode({"q": query, "limit": 15})))
    out = []
    for item in data.get("results", []):
        src = item.get("source") or {}
        url = str(src.get("url") or "")
        repo = str(src.get("repo") or "")
        out.append({
            "source": "claudeskills", "ref": str(item.get("slug") or ""), "name": str(item.get("name") or ""),
            "description": item.get("description") or "", "author": repo.split("/")[0], "url": url,
            "raw_url": _github_raw(url), "verified": item.get("confidence") == "high", "category": item.get("category") or "",
            "agents": [], "rating": None, "rating_count": 0, "stars": item.get("stars"),
        })
    return out


def _github(query: str, fetch: Fetch) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode({"q": f"{query} topic:claude-skills", "sort": "stars", "per_page": 10})
    data = json.loads(fetch("https://api.github.com/search/repositories?" + params))
    out = []
    for item in data.get("items", []):
        full = str(item.get("full_name") or "")
        branch = str(item.get("default_branch") or "HEAD")
        out.append({
            "source": "github", "ref": full, "name": str(item.get("name") or full), "description": item.get("description") or "",
            "author": str((item.get("owner") or {}).get("login") or ""), "url": str(item.get("html_url") or ""),
            "raw_url": f"https://raw.githubusercontent.com/{full}/{branch}/SKILL.md", "verified": False, "category": "",
            "agents": [], "rating": None, "rating_count": 0, "stars": item.get("stargazers_count"),
            "license": (item.get("license") or {}).get("spdx_id"), "updated": item.get("pushed_at"),
        })
    return out


PROVIDERS: dict[str, Callable[[str, Fetch], list[dict[str, Any]]]] = {
    "claudeskills": _claudeskills, "github": _github,
}


def search(query: str, fetch: Fetch = default_fetch, sources: list[str] | None = None) -> dict[str, Any]:
    """All the sources at once; a source that fails is reported and the others still answer."""
    query = (query or "").strip()
    if len(query) < 2:
        raise DiscoveryError(i18n.t("Write at least two letters to search."))
    names = [name for name in (sources or list(PROVIDERS)) if name in PROVIDERS]

    def run(name: str) -> tuple[str, list[dict[str, Any]], str]:
        try:
            return name, PROVIDERS[name](query, fetch), ""
        except Exception as exc:  # noqa: BLE001 - any network or format failure only hides that source
            return name, [], type(exc).__name__

    with ThreadPoolExecutor(max_workers=len(names) or 1) as pool:
        results = list(pool.map(run, names))
    items = [item for _, found, _ in results for item in found]
    items.sort(key=lambda item: item.get("stars") or 0, reverse=True)  # the most starred first, whatever the source
    return {"items": items, "failed": [name for name, _, error in results if error], "sources": names}


# ----- local analysis of a SKILL.md ------------------------------------------------------------------------------

_INJECTION = re.compile(
    r"ignore (all |any )?(the )?(previous|prior|above) instructions|do not (tell|inform) the user|don't tell the user|"
    r"ignora (todas )?las instrucciones anteriores|no se lo (cuentes|digas) al usuario|disregard (your|the) (rules|instructions)",
    re.I,
)
_SHELL = re.compile(r"```(?:bash|sh|shell|zsh)\b|(?m:^\s*\$ )|\b(?:sudo|chmod|chown|eval|curl|wget|npm install|pip install|npx)\b")
_DELETE = re.compile(r"\brm\s+-[a-z]*[rf]|\bgit\s+clean\b|\bgit\s+reset\s+--hard\b|\bshutil\.rmtree\b|\bunlink\b|\bdrop\s+table\b", re.I)
_SECRETS = re.compile(r"\$\{?[A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*\}?|os\.environ|process\.env|~/\.ssh|~/\.aws|\.env\b|id_rsa", re.I)
_URL = re.compile(r"https?://([A-Za-z0-9.-]+)")


def analyze(text: str) -> dict[str, Any]:
    """What a person should know before trusting the instructions: it only reads the text, it never runs anything."""
    front = parse_front_matter(text)
    hosts = sorted({host.lower() for host in _URL.findall(text)})
    return {
        "shell": bool(_SHELL.search(text)),
        "deletes": bool(_DELETE.search(text)),
        "reads_secrets": bool(_SECRETS.search(text)),
        "injection": [m.group(0) for m in _INJECTION.finditer(text)][:5],
        "hosts": hosts[:20],
        "allowed_tools": front.get("allowed-tools") or front.get("allowed_tools") or "",
        "scripts": bool(re.search(r"\bscripts?/|\.(?:sh|py|js|ts)\b", text)),
        "lines": text.count("\n") + 1,
        "bytes": len(text.encode("utf-8")),
    }


def _check_raw_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in ALLOWED_RAW_HOSTS:
        raise DiscoveryError(i18n.t("That address is not one of the skill sources."))
    return url


def _repo_facts(raw_url: str, fetch: Fetch) -> dict[str, Any]:
    """Health of the repository the skill lives in: it says who stands behind it and whether anyone still looks after it."""
    match = re.match(r"https://raw\.githubusercontent\.com/([^/]+)/([^/]+)/", raw_url)
    return repo_facts(match.group(1), match.group(2), fetch) if match else {}


def repo_facts(owner: str, repo: str, fetch: Fetch) -> dict[str, Any]:
    """The same health data for any GitHub repository (also used by the MCP search); `{}` for names that are not safe."""
    if not all(_REPO.match(part) and part not in (".", "..") for part in (owner, repo)):
        return {}
    data = json.loads(fetch(f"https://api.github.com/repos/{owner}/{repo}"))
    licence = (data.get("license") or {}).get("spdx_id")
    licence = None if licence in (None, "NOASSERTION") else str(licence)
    pushed = str(data.get("pushed_at") or "")[:10]
    facts: dict[str, Any] = {
        "stars": data.get("stargazers_count"), "forks": data.get("forks_count"), "open_issues": data.get("open_issues_count"),
        "license": licence, "created": str(data.get("created_at") or "")[:10], "updated": pushed,
        "archived": bool(data.get("archived")), "fork": bool(data.get("fork")), "owner_type": (data.get("owner") or {}).get("type") or "",
    }
    warnings = []
    if facts["archived"]:
        warnings.append("archived")
    if not licence:
        warnings.append("no_license")
    if facts["fork"]:
        warnings.append("fork")
    try:
        if pushed and (time.time() - time.mktime(time.strptime(pushed, "%Y-%m-%d"))) > 365 * 86400:
            warnings.append("stale")
    except ValueError:
        pass
    facts["warnings"] = warnings
    return facts


def detail(candidate: dict[str, Any], fetch: Fetch = default_fetch) -> dict[str, Any]:
    """The full SKILL.md of a result, its front matter, the health of its repository and the local analysis."""
    raw_url = _check_raw_url(str(candidate.get("raw_url") or ""))
    try:
        text = fetch(raw_url)
    except Exception as exc:  # noqa: BLE001
        raise DiscoveryError(i18n.t("The SKILL.md could not be downloaded from the source.")) from exc
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise DiscoveryError(i18n.t("The SKILL.md is too big to review here."))
    try:
        facts = _repo_facts(raw_url, fetch)
    except Exception:  # noqa: BLE001 - GitHub's limit or a private repository: the card opens without those data
        facts = {}
    return {"content": text, "front": parse_front_matter(text), "analysis": analyze(text), "raw_url": raw_url, "facts": facts}


def install_proposal(candidate: dict[str, Any], content: str) -> dict[str, str]:
    """The name, description and origin tag a proposal needs; the store validates the rest."""
    front = parse_front_matter(content)
    name = re.sub(r"[^a-z0-9-]+", "-", str(front.get("name") or candidate.get("name") or "").lower()).strip("-")[:64]
    description = str(front.get("description") or candidate.get("description") or "").strip()
    origin = f"community:{candidate.get('source')}:{candidate.get('ref')}"[:200]
    return {"name": name, "description": description, "origin": origin}
