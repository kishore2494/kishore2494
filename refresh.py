#!/usr/bin/env python3
"""
Refresh the live numbers on the profile card (Uptime, Repos, Commits, Stars,
Followers), then redraw profile.svg with gen.py and update README's alt text.

Runs daily from .github/workflows/refresh-card.yml. It used to be an n8n job on
a VPS, which stopped on 2026-10-08 when the server went away; this needs no
server at all.

Token: PROFILE_TOKEN (a personal token, sees private-repo commits as your own)
or the workflow's GITHUB_TOKEN (private-repo work is still counted, via
restrictedContributionsCount). Any API failure exits non-zero WITHOUT touching
the card, so a bad run can never publish zeros.

    GITHUB_TOKEN=$(gh auth token) python3 refresh.py      # local run
"""
import calendar
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path

USER = os.environ.get("PROFILE_USER", "kishore2494")
HERE = Path(__file__).resolve().parent
API = "https://api.github.com"
# Exactly the flags the published card was drawn with (NOTES.md "Regenerating").
GEN_FLAGS = ["--ramp", "andrew", "--invert", "--percentile", "38", "--aspect", "0.25",
             "--crop", "250,92,780,575", "--width", "130", "--art-font-size", "7"]


def _token():
    t = os.environ.get("PROFILE_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not t:
        sys.exit("Set PROFILE_TOKEN or GITHUB_TOKEN")
    return t


def _req(url, body=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": f"Bearer {_token()}", "Accept": "application/vnd.github+json",
        "User-Agent": "profile-card-refresh"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read())


def _graphql(query):
    out = _req(f"{API}/graphql", {"query": query})
    if out.get("errors"):
        raise RuntimeError(out["errors"])
    return out["data"]


def _add_months(d: date, n: int) -> date:
    y, mo = d.year + (d.month - 1 + n) // 12, (d.month - 1 + n) % 12 + 1
    return date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def account_age(created: date, today: date) -> str:
    """Calendar difference, e.g. '4 years, 8 months, 12 days'. Whole months
    are counted from the start date (clamped to short months), the rest is days."""
    months = (today.year - created.year) * 12 + (today.month - created.month)
    if _add_months(created, months) > today:
        months -= 1
    days = (today - _add_months(created, months)).days
    return f"{months // 12} years, {months % 12} months, {days} days"


def fetch_stats():
    u = _req(f"{API}/users/{USER}")
    stars, page = 0, 1
    while True:
        repos = _req(f"{API}/users/{USER}/repos?type=owner&per_page=100&page={page}")
        stars += sum(r["stargazers_count"] for r in repos if not r["fork"])
        if len(repos) < 100:
            break
        page += 1
    created = datetime.fromisoformat(u["created_at"].replace("Z", "+00:00"))
    commits = 0
    for year in range(created.year, datetime.now(timezone.utc).year + 1):
        cc = _graphql(
            f'{{ user(login: "{USER}") {{ contributionsCollection('
            f'from: "{year}-01-01T00:00:00Z", to: "{year}-12-31T23:59:59Z") '
            f'{{ totalCommitContributions restrictedContributionsCount }} }} }}'
        )["user"]["contributionsCollection"]
        commits += cc["totalCommitContributions"] + cc["restrictedContributionsCount"]
    return {"Uptime": account_age(created.date(), datetime.now(timezone.utc).date()),
            "Repos": str(u["public_repos"]), "Commits": str(commits),
            "Stars": str(stars), "Followers": str(u["followers"])}


def main():
    stats = fetch_stats()                      # raises before any file is touched
    cfg_path = HERE / "profile.json"
    cfg = json.loads(cfg_path.read_text())
    for section in cfg["sections"]:
        for item in section["items"]:
            if item[0] in stats:
                item[1] = stats[item[0]]
    cfg_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    subprocess.run([sys.executable, str(HERE / "gen.py"), "--image", str(HERE / "portrait.png"),
                    "--config", str(cfg_path), "--out", str(HERE / "profile.svg"), *GEN_FLAGS],
                   check=True, stdout=subprocess.DEVNULL)
    readme = HERE / "README.md"
    readme.write_text(re.sub(
        r"\d+ repos, \d+ commits, \d+ followers",
        f"{stats['Repos']} repos, {stats['Commits']} commits, {stats['Followers']} followers",
        readme.read_text()))
    print(f"{stats['Repos']} repos, {stats['Commits']} commits, "
          f"{stats['Stars']} stars, {stats['Followers']} followers")


if __name__ == "__main__":
    main()
