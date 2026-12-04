#!/usr/bin/env python3
"""
Self-contained SVG asset generator for github.com/leolion3.

Generates dark and light theme SVGs for the profile README using only the
Python standard library (zero external dependencies, zero third-party widgets).
When run in GitHub Actions (or locally without --offline), it refreshes live
GitHub statistics directly from the GitHub API using GITHUB_TOKEN.
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
CACHE_FILE = Path(__file__).resolve().parent / "stats_cache.json"

SANS = "-apple-system, BlinkMacSystemFont, 'Segoe UI', Inter, Helvetica, Arial, sans-serif"
MONO = "ui-monospace, SFMono-Regular, 'JetBrains Mono', Menlo, Monaco, Consolas, monospace"

THEMES = {
    "dark": {
        "bg": "#020617",
        "bg_alt": "#0f172a",
        "card": "#0f172a",
        "card_inner": "#162033",
        "pill_bg": "#1e293b",
        "border": "#1e293b",
        "border_strong": "#334155",
        "highlight": "rgba(255,255,255,0.08)",
        "grid_dot": "#1e293b",
        "text": "#f8fafc",
        "text_sub": "#cbd5e1",
        "text_muted": "#94a3b8",
        "text_dim": "#64748b",
        "lime": "#b5e853",
        "lime_bg": "rgba(181,232,83,0.12)",
        "lime_border": "rgba(181,232,83,0.35)",
        "lime_ink": "#020617",
        "isra_green": "#22c55e",
        "isra_green_bg": "rgba(34,197,94,0.12)",
        "isra_green_border": "rgba(34,197,94,0.35)",
        "isra_orange": "#f97316",
        "isra_orange_bg": "rgba(249,115,22,0.14)",
        "glass_blue": "#38bdf8",
        "glass_blue_bg": "rgba(56,189,248,0.12)",
        "glass_blue_border": "rgba(56,189,248,0.35)",
        "code_key": "#94a3b8",
        "code_str": "#b5e853",
        "code_url": "#38bdf8",
        "code_arr": "#fb923c",
        "code_brace": "#475569",
        "bar_track": "#1e293b",
    },
    "light": {
        "bg": "#f8fafc",
        "bg_alt": "#ffffff",
        "card": "#ffffff",
        "card_inner": "#f8fafc",
        "pill_bg": "#f1f5f9",
        "border": "#e2e8f0",
        "border_strong": "#cbd5e1",
        "highlight": "rgba(255,255,255,0.9)",
        "grid_dot": "#cbd5e1",
        "text": "#0f172a",
        "text_sub": "#334155",
        "text_muted": "#475569",
        "text_dim": "#64748b",
        "lime": "#4d7c0f",
        "lime_bg": "#ecfccb",
        "lime_border": "#bef264",
        "lime_ink": "#ffffff",
        "isra_green": "#15803d",
        "isra_green_bg": "#dcfce7",
        "isra_green_border": "#86efac",
        "isra_orange": "#ea580c",
        "isra_orange_bg": "#ffedd5",
        "glass_blue": "#0284c7",
        "glass_blue_bg": "#e0f2fe",
        "glass_blue_border": "#7dd3fc",
        "code_key": "#475569",
        "code_str": "#3f6212",
        "code_url": "#0369a1",
        "code_arr": "#c2410c",
        "code_brace": "#94a3b8",
        "bar_track": "#e2e8f0",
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
    "Other": "#64748b",
}


def esc(text: object) -> str:
    return html.escape(str(text), quote=True)


def github_request(url: str, token: str | None = None, payload: dict | None = None) -> dict | list:
    headers = {
        "User-Agent": "leolion3-self-contained-profile",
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

        for r in own:
            if r.get("name", "").lower() == "glassdock":
                stats["glassdock_stars"] = int(r.get("stargazers_count", stats.get("glassdock_stars", 0)))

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

        try:
            release = github_request(
                f"https://api.github.com/repos/{username}/GlassDock/releases/latest",
                token,
            )
            tag = release.get("tag_name")
            if tag:
                stats["glassdock_version"] = tag
        except Exception:
            pass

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


def render_hero(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    glow_op_1 = "0.14" if is_dark else "0.18"
    glow_op_2 = "0.11" if is_dark else "0.14"
    glow_op_3 = "0.08" if is_dark else "0.10"
    term_bg = "#070d1d" if is_dark else "#ffffff"
    term_header = "#0c1529" if is_dark else "#f1f5f9"
    quote_bg = "rgba(30,41,59,0.72)" if is_dark else "#ffffff"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="278" viewBox="0 0 900 278" fill="none" role="img" aria-label="Leonard Haddad — Software Engineer, AI Consultant, and CEO at IsraTech">
  <defs>
    <linearGradient id="heroBg" x1="0" y1="0" x2="900" y2="278" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{t['bg']}"/>
      <stop offset="55%" stop-color="{t['bg_alt']}"/>
      <stop offset="100%" stop-color="{t['bg']}"/>
    </linearGradient>
    <radialGradient id="glowLime" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(180 80) rotate(20) scale(310 210)">
      <stop offset="0%" stop-color="#b5e853" stop-opacity="{glow_op_1}"/>
      <stop offset="100%" stop-color="#b5e853" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowBlue" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(760 65) rotate(-15) scale(280 200)">
      <stop offset="0%" stop-color="#38bdf8" stop-opacity="{glow_op_2}"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="glowOrange" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(470 265) scale(250 110)">
      <stop offset="0%" stop-color="#f97316" stop-opacity="{glow_op_3}"/>
      <stop offset="100%" stop-color="#f97316" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="topAccent" x1="0" y1="0" x2="900" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#b5e853"/>
      <stop offset="48%" stop-color="#22c55e"/>
      <stop offset="72%" stop-color="#f97316"/>
      <stop offset="100%" stop-color="#38bdf8"/>
    </linearGradient>
    <pattern id="dotGrid" width="22" height="22" patternUnits="userSpaceOnUse">
      <circle cx="2" cy="2" r="0.9" fill="{t['grid_dot']}" opacity="0.65"/>
    </pattern>
    <clipPath id="heroClip">
      <rect width="900" height="278" rx="18"/>
    </clipPath>
    <style>
      .pulse-dot {{ animation: pulse 2.4s ease-in-out infinite; }}
      .pulse-ring {{ animation: ring 2.4s ease-out infinite; }}
      @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.45; }} }}
      @keyframes ring {{ 0% {{ opacity: 0.6; r: 3.5; }} 100% {{ opacity: 0; r: 9; }} }}
    </style>
  </defs>

  <g clip-path="url(#heroClip)">
    <rect width="900" height="278" fill="url(#heroBg)"/>
    <rect width="900" height="278" fill="url(#dotGrid)"/>
    <rect width="900" height="278" fill="url(#glowLime)"/>
    <rect width="900" height="278" fill="url(#glowBlue)"/>
    <rect width="900" height="278" fill="url(#glowOrange)"/>
    <rect x="0" y="0" width="900" height="3" fill="url(#topAccent)"/>

    <!-- Top-left monogram & location -->
    <g transform="translate(32, 24)">
      <rect width="34" height="34" rx="9" fill="{t['lime']}"/>
      <text x="17" y="22.5" text-anchor="middle" font-family="{SANS}" font-size="14.5" font-weight="800" fill="{t['lime_ink']}" letter-spacing="-0.5">LH.</text>
      <text x="46" y="14" font-family="{MONO}" font-size="11" font-weight="600" fill="{t['text_muted']}" letter-spacing="0.6">~/leolion3</text>
      <text x="46" y="30" font-family="{MONO}" font-size="10" fill="{t['text_dim']}">BREMEN, GERMANY  ·  ISRAELI-GERMAN</text>
    </g>

    <!-- Status Pill -->
    <g>
      <rect x="668" y="22" width="200" height="26" rx="13" fill="{t['isra_green_bg']}" stroke="{t['isra_green_border']}" stroke-width="1"/>
      <circle class="pulse-ring" cx="686" cy="35" r="3.5" fill="{t['isra_green']}"/>
      <circle class="pulse-dot" cx="686" cy="35" r="3.5" fill="{t['isra_green']}"/>
      <text x="698" y="38.5" font-family="{MONO}" font-size="10.2" font-weight="600" fill="{t['isra_green']}">CEO @ ISRATECH · ACTIVE</text>
    </g>

    <!-- Main Hero Typography -->
    <text x="32" y="114" font-family="{SANS}" font-size="35" font-weight="800" fill="{t['text']}" letter-spacing="-1">Hi, I'm <tspan fill="{t['lime']}">Leonard Haddad</tspan></text>
    <text x="32" y="144" font-family="{SANS}" font-size="15" font-weight="500" fill="{t['text_sub']}">Software Engineer  ·  AI Consultant  ·  Founder &amp; CEO at IsraTech</text>

    <!-- Signature Quote Pill -->
    <g transform="translate(32, 166)">
      <rect width="396" height="40" rx="11" fill="{quote_bg}" stroke="{t['border_strong']}" stroke-width="1"/>
      <path d="M22 10L15 21H20.5L18.8 29.5L27.5 18H22L22 10Z" fill="{t['lime']}"/>
      <text x="38" y="24.5" font-family="{SANS}" font-size="13.5" font-style="italic" font-weight="500" fill="{t['text_sub']}">"A whole IT department — in one person."</text>
    </g>

    <!-- Bottom Capability Strip -->
    <g transform="translate(32, 226)">
      <rect width="132" height="25" rx="12.5" fill="{t['lime_bg']}" stroke="{t['lime_border']}" stroke-width="1"/>
      <text x="66" y="16" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="{t['lime']}">10+ YRS SHIPPING</text>

      <rect x="140" width="144" height="25" rx="12.5" fill="{t['isra_orange_bg']}" stroke="{t['isra_orange']}" stroke-opacity="0.35" stroke-width="1"/>
      <text x="212" y="16" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="{t['isra_orange']}">AI &amp; CLOUD SYSTEMS</text>

      <rect x="292" width="136" height="25" rx="12.5" fill="{t['glass_blue_bg']}" stroke="{t['glass_blue_border']}" stroke-width="1"/>
      <text x="360" y="16" text-anchor="middle" font-family="{MONO}" font-size="10" font-weight="600" fill="{t['glass_blue']}">OPEN-SOURCE DEV</text>
    </g>

    <!-- Right-side Frosted Glass Identity Terminal -->
    <g transform="translate(534, 62)">
      <rect width="334" height="190" rx="14" fill="{term_bg}" stroke="{t['border_strong']}" stroke-width="1"/>
      <path d="M0 14C0 6.268 6.268 0 14 0H320C327.732 0 334 6.268 334 14V32H0V14Z" fill="{term_header}"/>
      <line x1="0" y1="32" x2="334" y2="32" stroke="{t['border']}" stroke-width="1"/>
      <circle cx="16" cy="16" r="4.5" fill="#f97316"/>
      <circle cx="30" cy="16" r="4.5" fill="#b5e853"/>
      <circle cx="44" cy="16" r="4.5" fill="#38bdf8"/>
      <text x="58" y="19.5" font-family="{MONO}" font-size="10.5" font-weight="600" fill="{t['text_muted']}">leonard.profile.json</text>
      <text x="318" y="19.5" text-anchor="end" font-family="{MONO}" font-size="9.5" fill="{t['text_dim']}">UTF-8</text>

      <text x="16" y="54" font-family="{MONO}" font-size="11.2" fill="{t['code_brace']}">{{</text>
      <text x="28" y="74" font-family="{MONO}" font-size="11.2" fill="{t['code_key']}">"role": <tspan fill="{t['code_str']}">"CEO &amp; Senior Engineer"</tspan>,</text>
      <text x="28" y="94" font-family="{MONO}" font-size="11.2" fill="{t['code_key']}">"portfolio": <tspan fill="{t['code_url']}">"leonardhaddad.com"</tspan>,</text>
      <text x="28" y="114" font-family="{MONO}" font-size="11.2" fill="{t['code_key']}">"company": <tspan fill="{t['code_url']}">"isratech.software"</tspan>,</text>
      <text x="28" y="134" font-family="{MONO}" font-size="11.2" fill="{t['code_key']}">"flagship": <tspan fill="{t['code_url']}">"glassdock.dev ({esc(stats['glassdock_version'])})"</tspan>,</text>
      <text x="28" y="154" font-family="{MONO}" font-size="11.2" fill="{t['code_key']}">"focus": <tspan fill="{t['code_arr']}">["AI", "Full-Stack", "Cloud"]</tspan></text>
      <text x="16" y="174" font-family="{MONO}" font-size="11.2" fill="{t['code_brace']}">}}</text>
    </g>
  </g>

  <rect x="0.5" y="0.5" width="899" height="277" rx="17.5" stroke="{t['border_strong']}" stroke-width="1"/>
</svg>
'''


def render_ecosystem_card(
    theme_name: str,
    accent_start: str,
    accent_end: str,
    badge_text: str,
    badge_color: str,
    badge_bg: str,
    badge_border: str,
    title: str,
    line1: str,
    line2: str,
    tags: list[str],
    icon_svg: str,
    cta: str,
) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    glow_op = "0.14" if is_dark else "0.10"

    # Build bottom tags with safe dynamic x spacing
    tag_els: list[str] = []
    cur_x = 24
    for tag in tags:
        w = max(58, int(len(tag) * 6.8 + 18))
        tag_els.append(
            f'<rect x="{cur_x}" y="170" width="{w}" height="24" rx="12" fill="{t["pill_bg"]}" stroke="{t["border_strong"]}" stroke-width="0.8"/>'
            f'<text x="{cur_x + w / 2:.1f}" y="185.5" text-anchor="middle" font-family="{MONO}" font-size="10.5" font-weight="500" fill="{t["text_sub"]}">{esc(tag)}</text>'
        )
        cur_x += w + 8

    tags_markup = "\n    ".join(tag_els)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="390" height="214" viewBox="0 0 390 214" fill="none" role="img" aria-label="{esc(title)}">
  <defs>
    <linearGradient id="bar" x1="0" y1="0" x2="390" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{accent_start}"/>
      <stop offset="100%" stop-color="{accent_end}"/>
    </linearGradient>
    <radialGradient id="cardGlow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(56 44) scale(170 110)">
      <stop offset="0%" stop-color="{accent_start}" stop-opacity="{glow_op}"/>
      <stop offset="100%" stop-color="{accent_start}" stop-opacity="0"/>
    </radialGradient>
    <clipPath id="cardClip">
      <rect width="390" height="214" rx="16"/>
    </clipPath>
  </defs>

  <g clip-path="url(#cardClip)">
    <rect width="390" height="214" fill="{t['card']}"/>
    <rect width="390" height="214" fill="url(#cardGlow)"/>
    <rect x="0" y="0" width="390" height="3.5" fill="url(#bar)"/>

    <!-- Icon Container -->
    <rect x="24" y="24" width="42" height="42" rx="11" fill="{badge_bg}" stroke="{badge_border}" stroke-width="1"/>
    <g transform="translate(33, 33)">{icon_svg}</g>

    <!-- Top-right Badge -->
    <rect x="234" y="31" width="132" height="24" rx="12" fill="{badge_bg}" stroke="{badge_border}" stroke-width="1"/>
    <text x="300" y="46.5" text-anchor="middle" font-family="{MONO}" font-size="10.5" font-weight="700" fill="{badge_color}">{esc(badge_text)}</text>

    <!-- Title & Description -->
    <text x="24" y="96" font-family="{SANS}" font-size="20" font-weight="750" fill="{t['text']}" letter-spacing="-0.4">{esc(title)}</text>
    <text x="24" y="121" font-family="{SANS}" font-size="13" fill="{t['text_muted']}">{esc(line1)}</text>
    <text x="24" y="140" font-family="{SANS}" font-size="13" fill="{t['text_muted']}">{esc(line2)}</text>

    <!-- Divider -->
    <line x1="24" y1="157" x2="366" y2="157" stroke="{t['border']}" stroke-width="1"/>

    <!-- Tags -->
    {tags_markup}

    <!-- CTA -->
    <text x="366" y="186" text-anchor="end" font-family="{MONO}" font-size="11.5" font-weight="700" fill="{badge_color}">{esc(cta)}</text>
  </g>

  <rect x="0.5" y="0.5" width="389" height="213" rx="15.5" stroke="{t['border_strong']}" stroke-width="1"/>
</svg>
'''


def render_button(theme_name: str, label: str, accent: str, icon_svg: str, primary_fill: bool = False) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    text_w = int(len(label) * 6.8)
    width = max(96, text_w + 48)
    if primary_fill:
        bg = accent
        border = accent
        text_color = "#0f172a" if accent.upper() in ("#FFDD00", "#B5E853") else "#ffffff"
        icon_color = text_color
    else:
        bg = t["card"] if not is_dark else "#0f172a"
        border = t["border_strong"]
        text_color = t["text"]
        icon_color = accent

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="36" viewBox="0 0 {width} 36" fill="none" role="img" aria-label="{esc(label)}">
  <rect x="0.5" y="0.5" width="{width - 1}" height="35" rx="9" fill="{bg}" stroke="{border}" stroke-width="1"/>
  <g transform="translate(13, 10)" color="{icon_color}">{icon_svg.replace("CURRENT_COLOR", icon_color)}</g>
  <text x="35" y="22.5" font-family="{SANS}" font-size="12.5" font-weight="650" fill="{text_color}">{esc(label)}</text>
</svg>
'''


def render_stack(theme_name: str) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    quad_bg = "#111b2e" if is_dark else "#f8fafc"
    pill_fill = "#1a263e" if is_dark else "#ffffff"

    quadrants = [
        (
            "LANGUAGES",
            t["lime"],
            [
                ("Python", "#3776ab"),
                ("Java SE/EE", "#f89820"),
                ("TypeScript", "#3178c6"),
                ("JavaScript", "#eab308"),
                ("Kotlin", "#a97bff"),
                ("Go", "#00add8"),
                ("C#", "#68217a"),
                ("C / C++", "#00599c"),
                ("SQL", "#38bdf8"),
                ("Bash", "#22c55e"),
            ],
        ),
        (
            "FRAMEWORKS & WEB",
            t["glass_blue"],
            [
                ("FastAPI", "#05998b"),
                ("Spring Boot", "#6db33f"),
                ("ReactJS", "#38bdf8"),
                ("Angular", "#dd0031"),
                ("Flask", "#94a3b8"),
                ("Django", "#22c55e"),
                ("Tailwind", "#38bdf8"),
                ("Flutter", "#54c5f8"),
            ],
        ),
        (
            "CLOUD & INFRASTRUCTURE",
            t["isra_orange"],
            [
                ("Docker", "#2496ed"),
                ("Kubernetes", "#326ce5"),
                ("AWS", "#ff9900"),
                ("Azure", "#0089d6"),
                ("RabbitMQ", "#ff6600"),
                ("Jenkins", "#d24939"),
                ("Linux", "#eab308"),
                ("UniFi", "#0559c9"),
            ],
        ),
        (
            "AI & DATA SYSTEMS",
            t["isra_green"],
            [
                ("OpenAI", "#10a37f"),
                ("Claude", "#d97757"),
                ("LLM Agents", "#b5e853"),
                ("TensorFlow", "#ff6f00"),
                ("PostgreSQL", "#336791"),
                ("MySQL", "#00758f"),
            ],
        ),
    ]

    quad_w = 418
    quad_h = 104
    parts: list[str] = []
    for q_idx, (cat, cat_color, items) in enumerate(quadrants):
        col = q_idx % 2
        row = q_idx // 2
        qx = 24 + col * (quad_w + 16)
        qy = 62 + row * (quad_h + 14)

        parts.append(
            f'<rect x="{qx}" y="{qy}" width="{quad_w}" height="{quad_h}" rx="12" fill="{quad_bg}" stroke="{t["border_strong"]}" stroke-width="1"/>'
            f'<rect x="{qx + 14}" y="{qy + 13}" width="3.5" height="13" rx="1.75" fill="{cat_color}"/>'
            f'<text x="{qx + 24}" y="{qy + 23.5}" font-family="{MONO}" font-size="10.5" font-weight="700" fill="{t["text_muted"]}" letter-spacing="0.7">{esc(cat)}</text>'
        )

        # Wrap pills cleanly inside quadrant (max 2 rows)
        px = qx + 14
        py = qy + 35
        max_x = qx + quad_w - 14
        row_num = 1
        for name, dot_color in items:
            est_text = sum(8.2 if c.isupper() else (4.0 if c in " ./" else 6.1) for c in name)
            pw = max(46, int(est_text + 29))
            if px + pw > max_x:
                px = qx + 14
                py += 31
                row_num += 1
            assert row_num <= 2, f"Pill '{name}' overflowed quadrant '{cat}' onto row {row_num}"
            assert px + pw <= max_x, f"Pill '{name}' overflowed right edge of quadrant '{cat}'"
            parts.append(
                f'<rect x="{px}" y="{py}" width="{pw}" height="25" rx="7" fill="{pill_fill}" stroke="{t["border_strong"]}" stroke-width="0.9"/>'
                f'<circle cx="{px + 10.5}" cy="{py + 12.5}" r="3.5" fill="{dot_color}"/>'
                f'<text x="{px + 19}" y="{py + 16.5}" font-family="{SANS}" font-size="11.5" font-weight="600" fill="{t["text_sub"]}">{esc(name)}</text>'
            )
            px += pw + 6

    quads_svg = "\n    ".join(parts)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="302" viewBox="0 0 900 302" fill="none" role="img" aria-label="Core Arsenal — Languages, Frameworks, Cloud, and AI Stack">
  <defs>
    <linearGradient id="stackTop" x1="0" y1="0" x2="900" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#b5e853"/>
      <stop offset="50%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#f97316"/>
    </linearGradient>
    <clipPath id="stackClip">
      <rect width="900" height="302" rx="16"/>
    </clipPath>
  </defs>

  <g clip-path="url(#stackClip)">
    <rect width="900" height="302" fill="{t['card']}"/>
    <rect x="0" y="0" width="900" height="3" fill="url(#stackTop)"/>

    <text x="24" y="38" font-family="{SANS}" font-size="17" font-weight="750" fill="{t['text']}" letter-spacing="-0.3">Core Arsenal</text>
    <text x="142" y="38" font-family="{MONO}" font-size="11" fill="{t['text_dim']}">// production languages, frameworks, cloud &amp; AI</text>
    <line x1="24" y1="50" x2="876" y2="50" stroke="{t['border']}" stroke-width="1"/>

    {quads_svg}
  </g>

  <rect x="0.5" y="0.5" width="899" height="301" rx="15.5" stroke="{t['border_strong']}" stroke-width="1"/>
</svg>
'''


def render_stats_card(theme_name: str, stats: dict) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    tile_bg = "#162033" if is_dark else "#f8fafc"

    now_year = dt.datetime.now(dt.timezone.utc).year
    years_active = max(1, now_year - int(stats.get("created_year", 2018)))

    if isinstance(stats.get("contributions_year"), int):
        metrics = [
            ("CONTRIBUTIONS", fmt_num(stats["contributions_year"]), "past 12 months", t["lime"]),
            ("TOTAL STARS", fmt_num(stats["total_stars"]), "across repos", t["isra_orange"]),
            ("PUBLIC REPOS", fmt_num(stats["public_repos"]), f"{stats['own_repos']} original", t["glass_blue"]),
            ("FOLLOWERS", fmt_num(stats["followers"]), f"{stats['total_forks']} forks", t["isra_green"]),
        ]
    else:
        metrics = [
            ("PUBLIC REPOS", fmt_num(stats["public_repos"]), f"{stats['own_repos']} original", t["lime"]),
            ("TOTAL STARS", fmt_num(stats["total_stars"]), "open source", t["isra_orange"]),
            ("TOTAL FORKS", fmt_num(stats["total_forks"]), "community", t["glass_blue"]),
            ("FOLLOWERS", fmt_num(stats["followers"]), f"since {stats['created_year']}", t["isra_green"]),
        ]

    tiles: list[str] = []
    for i, (label, val, sub, color) in enumerate(metrics):
        x = 24 + i * 138
        tiles.append(
            f'<rect x="{x}" y="68" width="128" height="100" rx="12" fill="{tile_bg}" stroke="{t["border_strong"]}" stroke-width="1"/>'
            f'<rect x="{x + 14}" y="80" width="24" height="3" rx="1.5" fill="{color}"/>'
            f'<text x="{x + 14}" y="100" font-family="{MONO}" font-size="9.5" font-weight="700" fill="{t["text_dim"]}" letter-spacing="0.5">{esc(label)}</text>'
            f'<text x="{x + 14}" y="134" font-family="{SANS}" font-size="28" font-weight="800" fill="{t["text"]}" letter-spacing="-0.8">{esc(val)}</text>'
            f'<text x="{x + 14}" y="155" font-family="{MONO}" font-size="10" fill="{t["text_muted"]}">{esc(sub)}</text>'
        )

    tiles_svg = "\n    ".join(tiles)
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="590" height="222" viewBox="0 0 590 222" fill="none" role="img" aria-label="GitHub Telemetry for {esc(stats['username'])}">
  <defs>
    <linearGradient id="stTop" x1="0" y1="0" x2="590" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#b5e853"/>
      <stop offset="100%" stop-color="#22c55e"/>
    </linearGradient>
    <clipPath id="stClip">
      <rect width="590" height="222" rx="16"/>
    </clipPath>
  </defs>

  <g clip-path="url(#stClip)">
    <rect width="590" height="222" fill="{t['card']}"/>
    <rect x="0" y="0" width="590" height="3" fill="url(#stTop)"/>

    <text x="24" y="38" font-family="{SANS}" font-size="17" font-weight="750" fill="{t['text']}">GitHub Telemetry</text>
    <text x="174" y="38" font-family="{MONO}" font-size="12" fill="{t['text_dim']}">@{esc(stats['username'])}</text>

    <rect x="434" y="21" width="132" height="24" rx="12" fill="{t['lime_bg']}" stroke="{t['lime_border']}" stroke-width="1"/>
    <circle cx="448" cy="33" r="3.5" fill="{t['lime']}"/>
    <text x="458" y="36.5" font-family="{MONO}" font-size="10" font-weight="700" fill="{t['lime']}">SELF-HOSTED</text>

    {tiles_svg}

    <line x1="24" y1="184" x2="566" y2="184" stroke="{t['border']}" stroke-width="1"/>
    <text x="24" y="204" font-family="{MONO}" font-size="10.5" fill="{t['text_dim']}">On GitHub {years_active}+ years (since {esc(stats['created_year'])})  ·  GlassDock {esc(stats['glassdock_version'])}</text>
    <text x="566" y="204" text-anchor="end" font-family="{MONO}" font-size="10.5" fill="{t['text_dim']}">Synced {esc(stats['updated_at'])}</text>
  </g>

  <rect x="0.5" y="0.5" width="589" height="221" rx="15.5" stroke="{t['border_strong']}" stroke-width="1"/>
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

    # Stacked horizontal bar
    bar_w = 542.0
    bar_x = 24.0
    bar_parts: list[str] = []
    cur = bar_x
    for idx, (lang, val) in enumerate(top):
        seg_w = (val / total) * bar_w
        if idx == len(top) - 1:
            seg_w = max(4.0, (bar_x + bar_w) - cur)
        else:
            seg_w = max(4.0, seg_w)
        color = LANG_COLORS.get(lang, "#64748b")
        bar_parts.append(f'<rect x="{cur:.2f}" y="66" width="{seg_w:.2f}" height="14" fill="{color}"/>')
        cur += seg_w

    # 2-column x 3-row legend
    legend_parts: list[str] = []
    for idx, (lang, val) in enumerate(top[:6]):
        pct = (val / total) * 100.0
        col = idx % 2
        row = idx // 2
        lx = 24 + col * 282
        ly = 104 + row * 34
        color = LANG_COLORS.get(lang, "#64748b")
        mini_w = max(4.0, min(140.0, (pct / 100.0) * 140.0))
        legend_parts.append(
            f'<circle cx="{lx + 6}" cy="{ly}" r="5" fill="{color}"/>'
            f'<text x="{lx + 20}" y="{ly + 4}" font-family="{SANS}" font-size="13" font-weight="650" fill="{t["text"]}">{esc(lang)}</text>'
            f'<text x="{lx + 258}" y="{ly + 4}" text-anchor="end" font-family="{MONO}" font-size="12" font-weight="600" fill="{t["text_muted"]}">{pct:.1f}%</text>'
            f'<rect x="{lx + 20}" y="{ly + 11}" width="238" height="4" rx="2" fill="{t["bar_track"]}"/>'
            f'<rect x="{lx + 20}" y="{ly + 11}" width="{(pct / 100.0) * 238:.1f}" height="4" rx="2" fill="{color}"/>'
        )

    bar_svg = "\n      ".join(bar_parts)
    legend_svg = "\n    ".join(legend_parts)
    lang_count = len(raw_langs)

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="590" height="222" viewBox="0 0 590 222" fill="none" role="img" aria-label="Language Footprint across {esc(stats['username'])} repositories">
  <defs>
    <linearGradient id="lgTop" x1="0" y1="0" x2="590" y2="0" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#f97316"/>
    </linearGradient>
    <clipPath id="lgClip">
      <rect width="590" height="222" rx="16"/>
    </clipPath>
    <clipPath id="barClip">
      <rect x="24" y="66" width="542" height="14" rx="7"/>
    </clipPath>
  </defs>

  <g clip-path="url(#lgClip)">
    <rect width="590" height="222" fill="{t['card']}"/>
    <rect x="0" y="0" width="590" height="3" fill="url(#lgTop)"/>

    <text x="24" y="38" font-family="{SANS}" font-size="17" font-weight="750" fill="{t['text']}">Language Footprint</text>
    <text x="566" y="38" text-anchor="end" font-family="{MONO}" font-size="11.5" fill="{t['text_dim']}">{lang_count} languages · original repos</text>

    <rect x="24" y="66" width="542" height="14" rx="7" fill="{t['bar_track']}"/>
    <g clip-path="url(#barClip)">
      {bar_svg}
    </g>

    {legend_svg}

    <text x="24" y="207" font-family="{MONO}" font-size="10.5" fill="{t['text_dim']}">Computed directly from GitHub API · zero external widgets</text>
  </g>

  <rect x="0.5" y="0.5" width="589" height="221" rx="15.5" stroke="{t['border_strong']}" stroke-width="1"/>
</svg>
'''


def render_divider(theme_name: str) -> str:
    op = "0.55" if theme_name == "dark" else "0.45"
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="8" viewBox="0 0 900 8" fill="none" role="presentation">
  <defs>
    <linearGradient id="divGrad" x1="0" y1="4" x2="900" y2="4" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#b5e853" stop-opacity="0"/>
      <stop offset="25%" stop-color="#b5e853" stop-opacity="{op}"/>
      <stop offset="50%" stop-color="#38bdf8" stop-opacity="{op}"/>
      <stop offset="75%" stop-color="#f97316" stop-opacity="{op}"/>
      <stop offset="100%" stop-color="#f97316" stop-opacity="0"/>
    </linearGradient>
  </defs>
  <rect x="0" y="3" width="900" height="2" rx="1" fill="url(#divGrad)"/>
</svg>
'''


def generate_all(stats: dict) -> None:
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)

    icon_portfolio = (
        '<circle cx="12" cy="12" r="9.5" stroke="{c}" stroke-width="1.8"/>'
        '<ellipse cx="12" cy="12" rx="4.2" ry="9.5" stroke="{c}" stroke-width="1.6"/>'
        '<line x1="2.8" y1="12" x2="21.2" y2="12" stroke="{c}" stroke-width="1.6"/>'
    )
    icon_isratech = (
        '<path d="M12 2.5L20 6V11.8C20 16.9 16.6 20.6 12 22C7.4 20.6 4 16.9 4 11.8V6L12 2.5Z" stroke="{c}" stroke-width="1.8" stroke-linejoin="round"/>'
        '<path d="M9 12.2L11.2 14.4L15.4 9.8" stroke="{c}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>'
    )
    icon_glassdock = (
        '<rect x="2.5" y="4.5" width="19" height="12.5" rx="2.5" stroke="{c}" stroke-width="1.8"/>'
        '<rect x="6" y="12.5" width="12" height="2.4" rx="1.2" fill="{c}"/>'
        '<line x1="8" y1="20" x2="16" y2="20" stroke="{c}" stroke-width="1.8" stroke-linecap="round"/>'
    )

    btn_icons = {
        "portfolio": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><circle cx="12" cy="12" r="9" stroke="CURRENT_COLOR" stroke-width="2"/><ellipse cx="12" cy="12" rx="4" ry="9" stroke="CURRENT_COLOR" stroke-width="1.8"/><line x1="3" y1="12" x2="21" y2="12" stroke="CURRENT_COLOR" stroke-width="1.8"/></svg>',
        "isratech": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M12 2.5L20 6V11.8C20 16.9 16.6 20.6 12 22C7.4 20.6 4 16.9 4 11.8V6L12 2.5Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/><path d="M9 12.2L11.2 14.4L15.4 9.8" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "glassdock": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><rect x="2.5" y="4.5" width="19" height="12.5" rx="2.5" stroke="CURRENT_COLOR" stroke-width="2"/><rect x="6" y="12.5" width="12" height="2.4" rx="1.2" fill="CURRENT_COLOR"/><line x1="8" y1="20" x2="16" y2="20" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
        "linkedin": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="3.5" stroke="CURRENT_COLOR" stroke-width="2"/><circle cx="8" cy="8.5" r="1.2" fill="CURRENT_COLOR"/><line x1="8" y1="11.5" x2="8" y2="16.5" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/><path d="M12 16.5V11.5M12 13C12 11.9 13 11.2 14.3 11.2C15.6 11.2 16.5 12 16.5 13.4V16.5" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
        "email": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><rect x="3" y="5" width="18" height="14" rx="2.5" stroke="CURRENT_COLOR" stroke-width="2"/><path d="M4 7L12 13L20 7" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "coffee": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M5 8H16V15C16 17.8 13.8 20 11 20H10C7.2 20 5 17.8 5 15V8Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/><path d="M16 10H18C19.4 10 20.5 11.1 20.5 12.5C20.5 13.9 19.4 15 18 15H16" stroke="CURRENT_COLOR" stroke-width="2"/><line x1="8" y1="4" x2="8" y2="6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/><line x1="12" y1="4" x2="12" y2="6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
    }

    for theme_name in ("dark", "light"):
        t = THEMES[theme_name]
        (ASSETS_DIR / f"hero-{theme_name}.svg").write_text(render_hero(theme_name, stats), encoding="utf-8")
        (ASSETS_DIR / f"stack-{theme_name}.svg").write_text(render_stack(theme_name), encoding="utf-8")
        (ASSETS_DIR / f"stats-{theme_name}.svg").write_text(render_stats_card(theme_name, stats), encoding="utf-8")
        (ASSETS_DIR / f"languages-{theme_name}.svg").write_text(render_languages_card(theme_name, stats), encoding="utf-8")
        (ASSETS_DIR / f"divider-{theme_name}.svg").write_text(render_divider(theme_name), encoding="utf-8")

        (ASSETS_DIR / f"card-portfolio-{theme_name}.svg").write_text(
            render_ecosystem_card(
                theme_name=theme_name,
                accent_start="#b5e853",
                accent_end="#65a30d",
                badge_text="PERSONAL HUB",
                badge_color=t["lime"],
                badge_bg=t["lime_bg"],
                badge_border=t["lime_border"],
                title="leonardhaddad.com",
                line1="Engineering portfolio, career timeline,",
                line2="research publications & 30+ OSS tools.",
                tags=["Portfolio", "Publications", "Arsenal"],
                icon_svg=icon_portfolio.format(c=t["lime"]),
                cta="Explore ↗",
            ),
            encoding="utf-8",
        )

        (ASSETS_DIR / f"card-isratech-{theme_name}.svg").write_text(
            render_ecosystem_card(
                theme_name=theme_name,
                accent_start="#22c55e",
                accent_end="#f97316",
                badge_text="FOUNDER & CEO",
                badge_color=t["isra_green"],
                badge_bg=t["isra_green_bg"],
                badge_border=t["isra_green_border"],
                title="isratech.software",
                line1="Digital Trust through Intelligence — AI",
                line2="consulting, cloud & Citadel security.",
                tags=["AI Systems", "Cloud", "Citadel"],
                icon_svg=icon_isratech.format(c=t["isra_green"]),
                cta="Visit ↗",
            ),
            encoding="utf-8",
        )

        gd_ver = stats.get("glassdock_version", "v1.3")
        (ASSETS_DIR / f"card-glassdock-{theme_name}.svg").write_text(
            render_ecosystem_card(
                theme_name=theme_name,
                accent_start="#38bdf8",
                accent_end="#0284c7",
                badge_text=f"OSS · {gd_ver.upper()}",
                badge_color=t["glass_blue"],
                badge_bg=t["glass_blue_bg"],
                badge_border=t["glass_blue_border"],
                title="glassdock.dev",
                line1="Ad-free dark-glass TV launcher for Fire",
                line2="TV, Android TV & Google TV in Kotlin.",
                tags=["Kotlin", "Home Assistant", "Auto-OTA"],
                icon_svg=icon_glassdock.format(c=t["glass_blue"]),
                cta="Launch ↗",
            ),
            encoding="utf-8",
        )

        buttons = [
            ("portfolio", "leonardhaddad.com", t["lime"], False),
            ("isratech", "isratech.software", t["isra_green"], False),
            ("glassdock", "glassdock.dev", t["glass_blue"], False),
            ("linkedin", "LinkedIn", "#0a66c2", False),
            ("email", "Email", t["isra_orange"], False),
            ("coffee", "Buy Me a Coffee", "#FFDD00", True),
        ]
        for key, label, accent, primary in buttons:
            (ASSETS_DIR / f"btn-{key}-{theme_name}.svg").write_text(
                render_button(theme_name, label, accent, btn_icons[key], primary_fill=primary),
                encoding="utf-8",
            )


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate self-contained GitHub profile SVG assets.")
    parser.add_argument("--offline", action="store_true", help="Skip GitHub API calls and render from stats_cache.json")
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
    print(f"Generated self-contained SVG assets in {ASSETS_DIR} (updated_at={stats['updated_at']}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
