#!/usr/bin/env python3
"""
Generates local SVG assets (link buttons, tech badges, GitHub stats, and
language breakdown) for github.com/leolion3 using only the Python standard
library.
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
LOGOS_DIR = ASSETS_DIR / "logos"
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


def png_data_uri(path: Path) -> str:
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:image/png;base64,{b64}"


def inline_svg_logo(path: Path, size: int, prefix: str) -> str:
    txt = path.read_text(encoding="utf-8").strip()
    txt = re.sub(r"<\?xml[^>]*\?>", "", txt).strip()
    txt = re.sub(r"<!--.*?-->", "", txt, flags=re.S).strip()
    vb_m = re.search(r'viewBox="([^"]+)"', txt)
    vb = vb_m.group(1) if vb_m else "0 0 512 512"
    inner = re.sub(r"^<svg[^>]*>", "", txt, count=1)
    inner = re.sub(r"</svg>\s*$", "", inner, count=1).strip()
    for i in set(re.findall(r'\bid="([^"]+)"', inner)):
        inner = inner.replace(f'id="{i}"', f'id="{prefix}_{i}"')
        inner = inner.replace(f"url(#{i})", f"url(#{prefix}_{i})")
        inner = inner.replace(f'href="#{i}"', f'href="#{prefix}_{i}"')
    return f'<svg width="{size}" height="{size}" viewBox="{vb}">{inner}</svg>'


def render_hero(theme_name: str, leolion_uri: str) -> str:
    is_dark = theme_name == "dark"
    w, h = 640, 294
    cx = w / 2.0

    if is_dark:
        bg_1, bg_2, bg_3 = "#040814", "#09142b", "#050a18"
        orb1, orb2, orb3 = "#0ea5e9", "#6366f1", "#2563eb"
        o1, o2, o3 = "0.34", "0.28", "0.26"
        panel_fill = "#0b1326"
        panel_op = "0.62"
        sheen_op = "0.14"
        rim_1, rim_2, rim_3 = "0.52", "0.14", "0.32"
        pill_fill, pill_op = "#0f1c36", "0.64"
        pill_rim_1, pill_rim_2 = "0.38", "0.10"
        text_main = "#f8fafc"
        text_sub = "#cbd5e1"
        text_muted = "#94a3b8"
        code_1 = "#e2e8f0"
        code_2 = "#38bdf8"
        bolt_color = "#facc15"
    else:
        bg_1, bg_2, bg_3 = "#e8f1ff", "#f4f8ff", "#e4ecff"
        orb1, orb2, orb3 = "#38bdf8", "#818cf8", "#60a5fa"
        o1, o2, o3 = "0.34", "0.26", "0.28"
        panel_fill = "#ffffff"
        panel_op = "0.68"
        sheen_op = "0.55"
        rim_1, rim_2, rim_3 = "0.95", "0.45", "0.75"
        pill_fill, pill_op = "#ffffff", "0.72"
        pill_rim_1, pill_rim_2 = "0.95", "0.38"
        text_main = "#0f172a"
        text_sub = "#334155"
        text_muted = "#475569"
        code_1 = "#0f172a"
        code_2 = "#0284c7"
        bolt_color = "#eab308"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="Hey, I'm Leonard Haddad — a whole IT department in one person, Real-life Tony Stark">
  <defs>
    <linearGradient id="hgBg" x1="0" y1="0" x2="{w}" y2="{h}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{bg_1}"/>
      <stop offset="52%" stop-color="{bg_2}"/>
      <stop offset="100%" stop-color="{bg_3}"/>
    </linearGradient>
    <radialGradient id="hgOrb1" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(110 55) rotate(20) scale(230 165)">
      <stop offset="0%" stop-color="{orb1}" stop-opacity="{o1}"/>
      <stop offset="100%" stop-color="{orb1}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="hgOrb2" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(540 240) rotate(-18) scale(240 160)">
      <stop offset="0%" stop-color="{orb2}" stop-opacity="{o2}"/>
      <stop offset="100%" stop-color="{orb2}" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="hgOrb3" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(340 265) scale(220 120)">
      <stop offset="0%" stop-color="{orb3}" stop-opacity="{o3}"/>
      <stop offset="100%" stop-color="{orb3}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="hgSheen" x1="20" y1="18" x2="360" y2="220" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{sheen_op}"/>
      <stop offset="45%" stop-color="#ffffff" stop-opacity="0.02"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="hgRim" x1="18" y1="16" x2="622" y2="278" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{rim_1}"/>
      <stop offset="48%" stop-color="#94a3b8" stop-opacity="{rim_2}"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="{rim_3}"/>
    </linearGradient>
    <linearGradient id="hgPillRim" x1="90" y1="166" x2="550" y2="258" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{pill_rim_1}"/>
      <stop offset="100%" stop-color="#38bdf8" stop-opacity="{pill_rim_2}"/>
    </linearGradient>
    <clipPath id="hgClip">
      <rect width="{w}" height="{h}" rx="22"/>
    </clipPath>
    <clipPath id="hgLogoClip">
      <circle cx="{cx:.1f}" cy="56" r="24"/>
    </clipPath>
  </defs>

  <g clip-path="url(#hgClip)">
    <!-- Liquid aurora backdrop -->
    <rect width="{w}" height="{h}" fill="url(#hgBg)"/>
    <rect width="{w}" height="{h}" fill="url(#hgOrb1)"/>
    <rect width="{w}" height="{h}" fill="url(#hgOrb2)"/>
    <rect width="{w}" height="{h}" fill="url(#hgOrb3)"/>

    <!-- Floating Liquid Glass Panel -->
    <rect x="16" y="16" width="{w - 32}" height="{h - 32}" rx="18" fill="{panel_fill}" fill-opacity="{panel_op}"/>
    <rect x="16" y="16" width="{w - 32}" height="{h - 32}" rx="18" fill="url(#hgSheen)"/>
    <rect x="16.5" y="16.5" width="{w - 33}" height="{h - 33}" rx="17.5" stroke="url(#hgRim)" stroke-width="1.2"/>

    <!-- Specular top edge highlight -->
    <line x1="76" y1="17.2" x2="564" y2="17.2" stroke="#ffffff" stroke-opacity="{ '0.35' if is_dark else '0.85' }" stroke-width="1" stroke-linecap="round"/>

    <!-- LeoLion Emblem -->
    <circle cx="{cx:.1f}" cy="56" r="25.5" fill="#ffffff" stroke="url(#hgRim)" stroke-width="1.5"/>
    <image href="{leolion_uri}" x="{cx - 24:.1f}" y="32" width="48" height="48" clip-path="url(#hgLogoClip)" preserveAspectRatio="xMidYMid slice"/>

    <!-- Headline & Subtitle -->
    <text x="{cx:.1f}" y="118" text-anchor="middle" font-family="{SANS}" font-size="31" font-weight="800" fill="{text_main}" letter-spacing="-0.6">Hey, I'm Leonard Haddad 👋</text>
    <text x="{cx:.1f}" y="145" text-anchor="middle" font-family="{SANS}" font-size="14.5" font-weight="500" fill="{text_sub}">Software engineer from Israel, living in Germany · IsraTech &amp; GlassDock</text>

    <!-- Nested Liquid Glass Slogan Pill -->
    <rect x="64" y="164" width="512" height="94" rx="15" fill="{pill_fill}" fill-opacity="{pill_op}" stroke="url(#hgPillRim)" stroke-width="1"/>
    <text x="{cx:.1f}" y="187" text-anchor="middle" font-family="{SANS}" font-size="12.5" font-style="italic" fill="{text_muted}">described by colleagues, clients, friends and family as</text>
    <text x="{cx:.1f}" y="213" text-anchor="middle" font-family="{MONO}" font-size="15.5" font-weight="700" fill="{code_1}">"a whole IT department - in one person."</text>
    <text x="{cx:.1f}" y="241" text-anchor="middle" font-family="{MONO}" font-size="16" font-weight="800" fill="{code_2}"><tspan fill="{bolt_color}">⚡</tspan> "Real-life Tony Stark" <tspan fill="{bolt_color}">⚡</tspan></text>
  </g>
</svg>
'''


def render_button(theme_name: str, label: str, icon_color: str, icon_svg: str, fill_bg: str | None = None) -> str:
    t = THEMES[theme_name]
    inner_w = max(84, int(est_width(label, 12.5) + 46))
    pad = 3
    w = inner_w + pad * 2
    h = 32 + pad * 2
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

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="{esc(label)}">
  <rect x="{pad + 0.5}" y="{pad + 0.5}" width="{inner_w - 1}" height="31" rx="8" fill="{bg}" stroke="{border}" stroke-width="1"/>
  <g transform="translate({pad + 11}, {pad + 8.5})">{icon_svg.replace("CURRENT_COLOR", ic)}</g>
  <text x="{pad + 32}" y="{pad + 20.5}" font-family="{SANS}" font-size="12.5" font-weight="600" fill="{text_color}">{esc(label)}</text>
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
    orb_color: str,
    mark_svg: str,
) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    pad = 4
    inner_w = 420
    inner_h = 186
    w = inner_w + pad * 2
    h = inner_h + pad * 2
    cx = w / 2.0

    # Center tags horizontally as a single balanced row
    tag_widths = [max(48, int(est_width(tag, 11.0) + 18)) for tag in tags]
    gap = 8
    total_tw = sum(tag_widths) + gap * max(0, len(tags) - 1)
    tx = cx - total_tw / 2.0
    tag_bg = "#0f1c36" if is_dark else "#ffffff"
    tag_op = "0.65" if is_dark else "0.75"
    tag_stroke = "rgba(255,255,255,0.14)" if is_dark else "#cbd5e1"
    tag_parts: list[str] = []
    for tag, tw in zip(tags, tag_widths):
        tag_parts.append(
            f'<rect x="{tx:.1f}" y="{pad + 146}" width="{tw}" height="24" rx="7" fill="{tag_bg}" fill-opacity="{tag_op}" stroke="{tag_stroke}" stroke-width="1"/>'
            f'<text x="{tx + tw / 2.0:.1f}" y="{pad + 162}" text-anchor="middle" font-family="{MONO}" font-size="11" fill="{t["text_sub"]}">{esc(tag)}</text>'
        )
        tx += tw + gap

    bg_1 = "#070e1d" if is_dark else "#f4f8ff"
    bg_2 = "#0d172e" if is_dark else "#ffffff"
    orb_op = "0.24" if is_dark else "0.20"
    sheen_op = "0.10" if is_dark else "0.55"
    rim_top = "0.38" if is_dark else "0.95"
    rim_bot = "0.18" if is_dark else "0.40"
    uid = re.sub(r"[^a-z0-9]", "", title.lower())[:10] + theme_name[0]

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="{esc(title)}">
  <defs>
    <linearGradient id="cbg_{uid}" x1="{pad}" y1="{pad}" x2="{pad + inner_w}" y2="{pad + inner_h}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{bg_1}"/>
      <stop offset="100%" stop-color="{bg_2}"/>
    </linearGradient>
    <radialGradient id="corb_{uid}" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate({cx:.1f} {pad + 34}) scale(170 95)">
      <stop offset="0%" stop-color="{orb_color}" stop-opacity="{orb_op}"/>
      <stop offset="100%" stop-color="{orb_color}" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="csh_{uid}" x1="{pad}" y1="{pad}" x2="{pad + 240}" y2="{pad + 140}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{sheen_op}"/>
      <stop offset="50%" stop-color="#ffffff" stop-opacity="0.01"/>
      <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="crim_{uid}" x1="{pad}" y1="{pad}" x2="{pad + inner_w}" y2="{pad + inner_h}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{rim_top}"/>
      <stop offset="55%" stop-color="#94a3b8" stop-opacity="0.16"/>
      <stop offset="100%" stop-color="{orb_color}" stop-opacity="{rim_bot}"/>
    </linearGradient>
    <clipPath id="cclip_{uid}">
      <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" rx="15"/>
    </clipPath>
  </defs>

  <g clip-path="url(#cclip_{uid})">
    <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" fill="url(#cbg_{uid})"/>
    <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" fill="url(#corb_{uid})"/>
    <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" fill="url(#csh_{uid})"/>
    <line x1="{pad + 48}" y1="{pad + 1}" x2="{pad + inner_w - 48}" y2="{pad + 1}" stroke="#ffffff" stroke-opacity="{ '0.32' if is_dark else '0.85' }" stroke-width="1" stroke-linecap="round"/>

    <g transform="translate({cx - 22:.1f}, {pad + 15})">{mark_svg}</g>

    <text x="{cx:.1f}" y="{pad + 80}" text-anchor="middle" font-family="{SANS}" font-size="16.5" font-weight="750" fill="{t['text']}">{esc(title)}</text>
    <text x="{cx:.1f}" y="{pad + 97}" text-anchor="middle" font-family="{MONO}" font-size="11.5" fill="{accent}">{esc(subtitle)}</text>

    <text x="{cx:.1f}" y="{pad + 119}" text-anchor="middle" font-family="{SANS}" font-size="12.8" fill="{t['text_sub']}">{esc(line1)}</text>
    <text x="{cx:.1f}" y="{pad + 136}" text-anchor="middle" font-family="{SANS}" font-size="12.8" fill="{t['text_muted']}">{esc(line2)}</text>

    {"".join(tag_parts)}
  </g>

  <rect x="{pad + 0.5}" y="{pad + 0.5}" width="{inner_w - 1}" height="{inner_h - 1}" rx="14.5" stroke="url(#crim_{uid})" stroke-width="1.1"/>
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
        "linkedin": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><rect x="3" y="3" width="18" height="18" rx="3.5" stroke="CURRENT_COLOR" stroke-width="2"/><circle cx="8" cy="8.5" r="1.2" fill="CURRENT_COLOR"/><line x1="8" y1="11.5" x2="8" y2="16.5" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/><path d="M12 16.5V11.5M12 13C12 11.9 13 11.2 14.3 11.2C15.6 11.2 16.5 12 16.5 13.4V16.5" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
        "email": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><rect x="3" y="5" width="18" height="14" rx="2.5" stroke="CURRENT_COLOR" stroke-width="2"/><path d="M4 7L12 13L20 7" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>',
        "merch": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><path d="M8.5 4L4 7L6 11L8 10V20H16V10L18 11L20 7L15.5 4C14.8 5.2 13.5 6 12 6C10.5 6 9.2 5.2 8.5 4Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/></svg>',
        "coffee": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none"><path d="M5 8H16V15C16 17.8 13.8 20 11 20H10C7.2 20 5 17.8 5 15V8Z" stroke="CURRENT_COLOR" stroke-width="2" stroke-linejoin="round"/><path d="M16 10H18C19.4 10 20.5 11.1 20.5 12.5C20.5 13.9 19.4 15 18 15H16" stroke="CURRENT_COLOR" stroke-width="2"/><line x1="8" y1="4" x2="8" y2="6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/><line x1="12" y1="4" x2="12" y2="6" stroke="CURRENT_COLOR" stroke-width="2" stroke-linecap="round"/></svg>',
    }

    gd_ver = stats.get("glassdock_version", "v1.3")
    pub_repos = stats.get("public_repos", 36)

    leolion_uri = png_data_uri(LOGOS_DIR / "leolion.png")
    isratech_uri = png_data_uri(LOGOS_DIR / "isratech.png")

    for theme_name in ("dark", "light"):
        t = THEMES[theme_name]
        (ASSETS_DIR / f"hero-{theme_name}.svg").write_text(render_hero(theme_name, leolion_uri), encoding="utf-8")
        (ASSETS_DIR / f"stats-{theme_name}.svg").write_text(render_stats_card(theme_name, stats), encoding="utf-8")
        (ASSETS_DIR / f"languages-{theme_name}.svg").write_text(render_languages_card(theme_name, stats), encoding="utf-8")

        blue = "#38bdf8" if theme_name == "dark" else "#0284c7"
        purple = "#a78bfa" if theme_name == "dark" else "#7c3aed"
        amber = "#eab308" if theme_name == "dark" else "#ca8a04"
        green = "#4ade80" if theme_name == "dark" else "#15803d"
        gd_inline = inline_svg_logo(LOGOS_DIR / "glassdock.svg", 44, f"gd_{theme_name}")

        card_marks = {
            "portfolio": (
                f'<defs><clipPath id="leo_c_{theme_name}"><rect width="44" height="44" rx="11"/></clipPath></defs>'
                f'<rect width="44" height="44" rx="11" fill="#ffffff"/>'
                f'<image href="{leolion_uri}" x="1" y="1" width="42" height="42" clip-path="url(#leo_c_{theme_name})" preserveAspectRatio="xMidYMid meet"/>'
                f'<rect x="0.5" y="0.5" width="43" height="43" rx="10.5" stroke="rgba(255,255,255,0.4)" stroke-width="1"/>'
            ),
            "isratech": (
                f'<defs><clipPath id="isra_c_{theme_name}"><rect width="44" height="44" rx="11"/></clipPath></defs>'
                f'<rect width="44" height="44" rx="11" fill="#ffffff"/>'
                f'<image href="{isratech_uri}" x="3" y="3" width="38" height="38" clip-path="url(#isra_c_{theme_name})" preserveAspectRatio="xMidYMid meet"/>'
                f'<rect x="0.5" y="0.5" width="43" height="43" rx="10.5" stroke="rgba(255,255,255,0.4)" stroke-width="1"/>'
            ),
            "glassdock": gd_inline,
            "projects": (
                f'<rect width="44" height="44" rx="11" fill="{"#111c33" if theme_name == "dark" else "#ffffff"}" stroke="{t["border"]}" stroke-width="1"/>'
                f'<g transform="translate(11, 11)"><svg width="22" height="22" viewBox="0 0 24 24" fill="none">'
                f'<polyline points="16 18 22 12 16 6" stroke="{amber}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
                f'<polyline points="8 6 2 12 8 18" stroke="{amber}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
                f'</svg></g>'
            ),
        }

        cards = [
            (
                "portfolio",
                "leonardhaddad.com",
                "Portfolio · Horváth.AI · ex-DLR & adesso",
                "Career timeline, academic theses, and 30+ open-source",
                "scripts & utilities across Python, Bash, and PowerShell.",
                ["Portfolio", "Publications", "Tools"],
                blue,
                "#2563eb",
            ),
            (
                "isratech",
                "isratech.software",
                "Founder & CEO · IsraTech",
                "AI integration, custom software architecture, cloud",
                "systems, and Citadel security & network infrastructure.",
                ["AI", "Consulting", "Citadel"],
                green,
                "#22c55e",
            ),
            (
                "glassdock",
                "glassdock.dev",
                f"Open Source · {gd_ver}",
                "Ad-free dark-glass custom TV launcher for Fire TV,",
                "Android TV & Google TV with Home Assistant webhooks.",
                ["Kotlin", "Fire TV", "Android TV"],
                purple,
                "#6366f1",
            ),
            (
                "projects",
                "More Builds & Research",
                f"{pub_repos} Public Repositories",
                "HP OfficeJet 8020 Proxy · SmellInspector ML Companion",
                "Easy File Transfer · RoboCup B-More-Human · RS3 Bot.",
                ["Python", "TypeScript", "C++"],
                amber,
                "#eab308",
            ),
        ]
        for key, title, sub, l1, l2, tags, accent, orb in cards:
            (ASSETS_DIR / f"card-{key}-{theme_name}.svg").write_text(
                render_project_card(theme_name, title, sub, l1, l2, tags, accent, orb, card_marks[key]),
                encoding="utf-8",
            )

        buttons = [
            ("linkedin", "LinkedIn", "#0a66c2", None),
            ("email", "Email", blue, None),
            ("merch", "Merch", purple, None),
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
