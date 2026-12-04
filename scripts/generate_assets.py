#!/usr/bin/env python3
"""
Generates local SVG assets (link buttons, tech badges, GitHub stats, and
language breakdown) for github.com/leolion3 using only the Python standard
library.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
CACHE_FILE = Path(__file__).resolve().parent / "stats_cache.json"

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace"

THEMES = {
    "dark": {
        "card": "#0d1117",
        "tile": "#161b22",
        "border": "#30363d",
        "divider": "#21262d",
        "text": "#f0f6fc",
        "text_sub": "#c9d1d9",
        "text_muted": "#8b949e",
        "accent": "#b5e853",
        "bar_track": "#21262d",
    },
    "light": {
        "card": "#ffffff",
        "tile": "#f6f8fa",
        "border": "#d0d7de",
        "divider": "#e5e7eb",
        "text": "#1f2328",
        "text_sub": "#334155",
        "text_muted": "#656d76",
        "accent": "#4d7c0f",
        "bar_track": "#eaeef2",
    },
}

LANG_COLORS = {
    "Python": "#3572A5",
    "Java": "#f89820",
    "TypeScript": "#3178c6",
    "Kotlin": "#A97BFF",
    "JavaScript": "#f1e05a",
    "Go": "#00ADD8",
    "C#": "#178600",
    "C++": "#f34b7d",
    "C": "#555555",
    "CSS": "#663399",
    "HTML": "#e34c26",
    "Shell": "#89e051",
    "PowerShell": "#012456",
    "Dockerfile": "#384d54",
    "Processing": "#0096D8",
    "Batchfile": "#C1F12E",
    "TeX": "#3D6117",
    "Other": "#8b949e",
}


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def est_width(text: str, size: float = 12.0) -> float:
    scale = size / 12.0
    total = 0.0
    for ch in text:
        if ch.isupper():
            total += 8.2 * scale
        elif ch in " ./-":
            total += 4.2 * scale
        else:
            total += 6.4 * scale
    return total


def github_request(url: str, token: str | None = None, payload: dict | None = None) -> dict | list:
    headers = {
        "User-Agent": "leolion3-profile-updater",
        "Accept": "application/vnd.github+json",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_live_stats(username: str, token: str | None, fallback: dict) -> dict:
    stats = dict(fallback)
    try:
        user = github_request(f"https://api.github.com/users/{username}", token)
        stats["username"] = user.get("login", username)
        stats["public_repos"] = int(user.get("public_repos", stats["public_repos"]))
        stats["followers"] = int(user.get("followers", stats["followers"]))
        stats["following"] = int(user.get("following", stats["following"]))
        created = user.get("created_at", "")
        if len(created) >= 4 and created[:4].isdigit():
            stats["created_year"] = int(created[:4])

        repos: list[dict] = []
        page = 1
        while page <= 5:
            batch = github_request(
                f"https://api.github.com/users/{username}/repos?per_page=100&page={page}",
                token,
            )
            if not batch:
                break
            repos.extend(batch)
            if len(batch) < 100:
                break
            page += 1

        stats["total_stars"] = sum(int(r.get("stargazers_count", 0)) for r in repos)
        stats["total_forks"] = sum(int(r.get("forks_count", 0)) for r in repos)
        own = [r for r in repos if not r.get("fork")]
        stats["own_repos"] = len(own)

        lang_bytes: dict[str, int] = {}
        for r in own:
            l_url = r.get("languages_url")
            if not l_url:
                continue
            try:
                l_data = github_request(l_url, token)
                for lang, count in l_data.items():
                    lang_bytes[lang] = lang_bytes.get(lang, 0) + int(count)
            except Exception:
                continue
        if lang_bytes:
            stats["languages"] = dict(sorted(lang_bytes.items(), key=lambda kv: -kv[1]))

        if token:
            try:
                gql = github_request(
                    "https://api.github.com/graphql",
                    token,
                    payload={
                        "query": """
                        query($login: String!) {
                          user(login: $login) {
                            contributionsCollection {
                              contributionCalendar {
                                totalContributions
                              }
                            }
                          }
                        }
                        """,
                        "variables": {"login": username},
                    },
                )
                contrib = (
                    gql.get("data", {})
                    .get("user", {})
                    .get("contributionsCollection", {})
                    .get("contributionCalendar", {})
                    .get("totalContributions")
                )
                if isinstance(contrib, int):
                    stats["contributions_year"] = contrib
            except Exception:
                pass

        stats["updated_at"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")
    except Exception as exc:
        print(f"[warn] Live fetch skipped ({exc}); using cached stats.", file=sys.stderr)
    return stats


def fmt_num(n: int) -> str:
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def render_button(theme_name: str, label: str, icon_color: str, icon_svg: str, fill_bg: str | None = None) -> str:
    t = THEMES[theme_name]
    w = max(84, int(est_width(label, 12.5) + 46))
    if fill_bg:
        bg = fill_bg
        border = fill_bg
        text_color = "#111827"
        ic = "#111827"
    else:
        bg = t["tile"]
        border = t["border"]
        text_color = t["text"]
        ic = icon_color

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="32" viewBox="0 0 {w} 32" fill="none" role="img" aria-label="{esc(label)}">
  <rect x="0.5" y="0.5" width="{w - 1}" height="31" rx="8" fill="{bg}" stroke="{border}" stroke-width="1"/>
  <g transform="translate(11, 8.5)">{icon_svg.replace("CURRENT_COLOR", ic)}</g>
  <text x="32" y="20.5" font-family="{SANS}" font-size="12.5" font-weight="600" fill="{text_color}">{esc(label)}</text>
</svg>
'''


def render_project_card(
    theme_name: str,
    title: str,
    subtitle: str,
    line1: str,
    line2: str,
    tags: list[str],
    accent: str,
    icon_svg: str,
) -> str:
    t = THEMES[theme_name]
    icon_bg = "#161b22" if theme_name == "dark" else "#f6f8fa"

    tag_parts: list[str] = []
    tx = 20
    for tag in tags:
        tw = max(46, int(est_width(tag, 11.0) + 18))
        tag_parts.append(
            f'<rect x="{tx}" y="114" width="{tw}" height="24" rx="6" fill="{t["tile"]}" stroke="{t["divider"]}" stroke-width="1"/>'
            f'<text x="{tx + tw / 2:.1f}" y="130" text-anchor="middle" font-family="{MONO}" font-size="11" fill="{t["text_sub"]}">{esc(tag)}</text>'
        )
        tx += tw + 8

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="420" height="156" viewBox="0 0 420 156" fill="none" role="img" aria-label="{esc(title)}">
  <rect x="0.5" y="0.5" width="419" height="155" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>

  <rect x="20" y="18" width="36" height="36" rx="9" fill="{icon_bg}" stroke="{t['border']}" stroke-width="1"/>
  <g transform="translate(29, 27)">{icon_svg.replace("CURRENT_COLOR", accent)}</g>

  <text x="68" y="34" font-family="{SANS}" font-size="16" font-weight="700" fill="{t['text']}">{esc(title)}</text>
  <text x="68" y="51" font-family="{MONO}" font-size="11.5" fill="{accent}">{esc(subtitle)}</text>
  <text x="400" y="35" text-anchor="end" font-family="{SANS}" font-size="16" fill="{t['text_muted']}">↗</text>

  <text x="20" y="78" font-family="{SANS}" font-size="13" fill="{t['text_sub']}">{esc(line1)}</text>
  <text x="20" y="97" font-family="{SANS}" font-size="13" fill="{t['text_muted']}">{esc(line2)}</text>

  {"".join(tag_parts)}
</svg>
'''


def render_stats_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    if isinstance(stats.get("contributions_year"), int):
        items = [
            ("Contributions (1y)", fmt_num(stats["contributions_year"]), t["accent"]),
            ("Total Stars", fmt_num(stats["total_stars"]), "#eab308"),
            ("Public Repos", fmt_num(stats["public_repos"]), "#38bdf8"),
            ("Followers", fmt_num(stats["followers"]), "#a78bfa"),
        ]
    else:
        items = [
            ("Public Repos", fmt_num(stats["public_repos"]), t["accent"]),
            ("Total Stars", fmt_num(stats["total_stars"]), "#eab308"),
            ("Total Forks", fmt_num(stats["total_forks"]), "#38bdf8"),
            ("Followers", fmt_num(stats["followers"]), "#a78bfa"),
        ]

    cells: list[str] = []
    for idx, (label, val, dot) in enumerate(items):
        col = idx % 2
        row = idx // 2
        x = 20 + col * 196
        y = 54 + row * 62
        cells.append(
            f'<rect x="{x}" y="{y}" width="184" height="52" rx="10" fill="{t["tile"]}" stroke="{t["divider"]}" stroke-width="1"/>'
            f'<circle cx="{x + 14}" cy="{y + 18}" r="3.5" fill="{dot}"/>'
            f'<text x="{x + 24}" y="{y + 22}" font-family="{SANS}" font-size="12" font-weight="500" fill="{t["text_muted"]}">{esc(label)}</text>'
            f'<text x="{x + 14}" y="{y + 43}" font-family="{SANS}" font-size="20" font-weight="750" fill="{t["text"]}">{esc(val)}</text>'
        )

    cells_svg = "\n  ".join(cells)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="420" height="190" viewBox="0 0 420 190" fill="none" role="img" aria-label="GitHub Stats for {esc(stats['username'])}">
  <rect x="0.5" y="0.5" width="419" height="189" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="20" y="34" font-family="{SANS}" font-size="16" font-weight="700" fill="{t['text']}">GitHub Stats</text>
  <text x="400" y="34" text-anchor="end" font-family="{MONO}" font-size="12" fill="{t['text_muted']}">@{esc(stats['username'])}</text>
  {cells_svg}
</svg>
'''


def render_languages_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    raw_langs: dict[str, int] = stats.get("languages", {})
    sorted_langs = sorted(raw_langs.items(), key=lambda kv: -kv[1])
    total = sum(v for _, v in sorted_langs) or 1

    top = sorted_langs[:5]
    other_bytes = sum(v for _, v in sorted_langs[5:])
    if other_bytes > 0:
        top.append(("Other", other_bytes))

    bar_x = 20.0
    bar_w = 380.0
    bar_parts: list[str] = []
    cur = bar_x
    for idx, (lang, val) in enumerate(top):
        seg_w = (val / total) * bar_w
        if idx == len(top) - 1:
            seg_w = max(4.0, (bar_x + bar_w) - cur)
        else:
            seg_w = max(4.0, seg_w)
        color = LANG_COLORS.get(lang, "#8b949e")
        bar_parts.append(f'<rect x="{cur:.2f}" y="54" width="{seg_w:.2f}" height="12" fill="{color}"/>')
        cur += seg_w

    legend_parts: list[str] = []
    for idx, (lang, val) in enumerate(top[:6]):
        pct = (val / total) * 100.0
        col = idx % 2
        row = idx // 2
        lx = 20 + col * 198
        ly = 94 + row * 34
        color = LANG_COLORS.get(lang, "#8b949e")
        legend_parts.append(
            f'<circle cx="{lx + 6}" cy="{ly}" r="5" fill="{color}"/>'
            f'<text x="{lx + 19}" y="{ly + 4.5}" font-family="{SANS}" font-size="13.5" font-weight="600" fill="{t["text"]}">{esc(lang)}</text>'
            f'<text x="{lx + 180}" y="{ly + 4.5}" text-anchor="end" font-family="{MONO}" font-size="12.5" fill="{t["text_muted"]}">{pct:.1f}%</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="420" height="190" viewBox="0 0 420 190" fill="none" role="img" aria-label="Top Languages for {esc(stats['username'])}">
  <defs>
    <clipPath id="langBar">
      <rect x="20" y="54" width="380" height="12" rx="6"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="419" height="189" rx="12" fill="{t['card']}" stroke="{t['border']}" stroke-width="1"/>
  <text x="20" y="34" font-family="{SANS}" font-size="16" font-weight="700" fill="{t['text']}">Top Languages</text>
  <rect x="20" y="54" width="380" height="12" rx="6" fill="{t['bar_track']}"/>
  <g clip-path="url(#langBar)">
    {"".join(bar_parts)}
  </g>
  {"".join(legend_parts)}
</svg>
'''


def generate_all(stats: dict) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    btn_icons = {
        "portfolio": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="CURRENT_COLOR" stroke-width="2"/><ellipse cx="12" cy="12" rx="4" ry="9" stroke="CURRENT_COLOR" stroke-width="1.8"/><line x1="3" y1="12" x2="21" y2="12" stroke="CURRENT_COLOR" stroke-width="1.8"/></svg>',
        "isratech": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><path d="M12 2.5L20 6V11.8C20 16.9 16.6 20.6 12 22C7.4 20.6 4 16.9 4 11.8V6L12 2.5Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/><path d="M9 12.2L11.2 14.4L15.4 9.8" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "glassdock": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><rect x="2.5" y="4.5" width="19" height="12.5" rx="2.5" stroke="CURRENT_COLOR" stroke-width="2"/><rect x="6" y="12.5" width="12" height="2.4" rx="1.2" fill="CURRENT_COLOR"/><line x1="8" y1="20" x2="16" y2="20" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
        "linkedin": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="3.5" stroke="CURRENT_COLOR" stroke-width="2"/><circle cx="8" cy="8.5" r="1.2" fill="CURRENT_COLOR"/><line x1="8" y1="11.5" x2="8" y2="16.5" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/><path d="M12 16.5V11.5M12 13C12 11.9 13 11.2 14.3 11.2C15.6 11.2 16.5 12 16.5 13.4V16.5" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
        "email": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><rect x="3" y="5" width="18" height="14" rx="2.5" stroke="CURRENT_COLOR" stroke-width="2"/><path d="M4 7L12 13L20 7" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "coffee": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><path d="M5 8H16V15C16 17.8 13.8 20 11 20H10C7.2 20 5 17.8 5 15V8Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/><path d="M16 10H18C19.4 10 20.5 11.1 20.5 12.5C20.5 13.9 19.4 15 18 15H16" stroke="CURRENT_COLOR" stroke-width="2"/><line x1="8" y1="4" x2="8" y2="6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/><line x1="12" y1="4" x2="12" y2="6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
    }

    card_icons = {
        "portfolio": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="CURRENT_COLOR" stroke-width="2"/><ellipse cx="12" cy="12" rx="4" ry="9" stroke="CURRENT_COLOR" stroke-width="1.8"/><line x1="3" y1="12" x2="21" y2="12" stroke="CURRENT_COLOR" stroke-width="1.8"/></svg>',
        "isratech": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none"><path d="M12 2.5L20 6V11.8C20 16.9 16.6 20.6 12 22C7.4 20.6 4 16.9 4 11.8V6L12 2.5Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/><path d="M9 12.2L11.2 14.4L15.4 9.8" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "glassdock": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none"><rect x="2.5" y="4.5" width="19" height="12.5" rx="2.5" stroke="CURRENT_COLOR" stroke-width="2"/><rect x="6" y="12.5" width="12" height="2.4" rx="1.2" fill="CURRENT_COLOR"/><line x1="8" y1="20" x2="16" y2="20" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
        "projects": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none"><polyline points="16 18 22 12 16 6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><polyline points="8 6 2 12 8 18" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    }

    gd_ver = stats.get("glassdock_version", "v1.3")
    pub_repos = stats.get("public_repos", 36)

    for theme_name in ("dark", "light"):
        t = THEMES[theme_name]
        (ASSETS_DIR / f"stats-{theme_name}.svg").write_text(render_stats_card(theme_name, stats), encoding="utf-8")
        (ASSETS_DIR / f"languages-{theme_name}.svg").write_text(render_languages_card(theme_name, stats), encoding="utf-8")

        cards = [
            (
                "portfolio",
                "leonardhaddad.com",
                "Portfolio · Horváth.AI · ex-DLR & adesso",
                "Career timeline, academic theses, and 30+ open-source",
                "scripts & utilities across Python, Bash, and PowerShell.",
                ["Portfolio", "Publications", "Tools"],
                t["accent"],
            ),
            (
                "isratech",
                "isratech.software",
                "Founder & CEO · IsraTech",
                "AI integration, custom software architecture, cloud",
                "systems, and Citadel security & network infrastructure.",
                ["AI", "Consulting", "Citadel"],
                "#38bdf8" if theme_name == "dark" else "#0284c7",
            ),
            (
                "glassdock",
                "glassdock.dev",
                f"Open Source · {gd_ver}",
                "Ad-free dark-glass custom TV launcher for Fire TV,",
                "Android TV & Google TV with Home Assistant webhooks.",
                ["Kotlin", "Fire TV", "Android TV"],
                "#a78bfa" if theme_name == "dark" else "#7c3aed",
            ),
            (
                "projects",
                "More Builds & Research",
                f"{pub_repos} Public Repositories",
                "HP OfficeJet 8020 Proxy · SmellInspector ML Companion",
                "Easy File Transfer · RoboCup B-More-Human · RS3 Bot.",
                ["Python", "TypeScript", "C++"],
                "#eab308" if theme_name == "dark" else "#ca8a04",
            ),
        ]
        for key, title, sub, l1, l2, tags, accent in cards:
            (ASSETS_DIR / f"card-{key}-{theme_name}.svg").write_text(
                render_project_card(theme_name, title, sub, l1, l2, tags, accent, card_icons[key]),
                encoding="utf-8",
            )

        buttons = [
            ("portfolio", "leonardhaddad.com", t["accent"], None),
            ("isratech", "isratech.software", "#38bdf8" if theme_name == "dark" else "#0284c7", None),
            ("glassdock", "glassdock.dev", "#a78bfa" if theme_name == "dark" else "#7c3aed", None),
            ("linkedin", "LinkedIn", "#0a66c2", None),
            ("email", "Email", t["text_muted"], None),
            ("coffee", "Buy Me a Coffee", "#111827", "#FFDD00"),
        ]
        for key, label, ic, fill_bg in buttons:
            (ASSETS_DIR / f"btn-{key}-{theme_name}.svg").write_text(
                render_button(theme_name, label, ic, btn_icons[key], fill_bg=fill_bg),
                encoding="utf-8",
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate local GitHub profile SVG assets.")
    parser.add_argument("--offline", action="store_true", help="Render from stats_cache.json without API calls")
    parser.add_argument("--username", default=os.environ.get("GITHUB_REPOSITORY_OWNER", "leolion3"))
    args = parser.parse_args()

    fallback = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
    if args.offline:
        stats = fallback
    else:
        token = os.environ.get("GITHUB_TOKEN")
        stats = fetch_live_stats(args.username, token, fallback)
        CACHE_FILE.write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")

    generate_all(stats)
    print(f"Generated assets in {ASSETS_DIR} (updated_at={stats['updated_at']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
