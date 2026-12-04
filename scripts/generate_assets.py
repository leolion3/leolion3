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
    w, h = 480, 218
    cx = w / 2.0

    if is_dark:
        glass_fill = "#ffffff"
        glass_op = "0.055"
        sheen_op = "0.07"
        rim_top, rim_bot = "0.22", "0.08"
        pill_fill, pill_op = "#ffffff", "0.045"
        pill_stroke = "rgba(255,255,255,0.12)"
        text_main = "#f0f6fc"
        text_sub = "#9ca3af"
        text_muted = "#8b949e"
        code_1 = "#e6edf3"
        code_2 = "#f0f6fc"
        bolt_color = "#eab308"
    else:
        glass_fill = "#0f172a"
        glass_op = "0.035"
        sheen_op = "0.45"
        rim_top, rim_bot = "0.14", "0.08"
        pill_fill, pill_op = "#ffffff", "0.72"
        pill_stroke = "rgba(15,23,42,0.10)"
        text_main = "#1f2328"
        text_sub = "#4b5563"
        text_muted = "#656d76"
        code_1 = "#1f2328"
        code_2 = "#0f172a"
        bolt_color = "#ca8a04"

    rim_col = "#ffffff" if is_dark else "#0f172a"
    top_glint = "rgba(255,255,255,0.28)" if is_dark else "rgba(255,255,255,0.85)"

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="Hey, I'm Leonard Haddad — a whole IT department in one person, Real-life Tony Stark">
  <defs>
    <linearGradient id="vhSheen" x1="0" y1="0" x2="{w * 0.65:.0f}" y2="{h * 0.75:.0f}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{sheen_op}"/>
      <stop offset="55%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="vhRim" x1="0" y1="0" x2="0" y2="{h}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{rim_col}" stop-opacity="{rim_top}"/>
      <stop offset="100%" stop-color="{rim_col}" stop-opacity="{rim_bot}"/>
    </linearGradient>
    <clipPath id="vhClip">
      <rect width="{w}" height="{h}" rx="20"/>
    </clipPath>
    <clipPath id="vhLogo">
      <circle cx="{cx:.1f}" cy="38" r="20"/>
    </clipPath>
  </defs>

  <g clip-path="url(#vhClip)">
    <rect width="{w}" height="{h}" fill="{glass_fill}" fill-opacity="{glass_op}"/>
    <rect width="{w}" height="{h}" fill="url(#vhSheen)"/>
    <line x1="48" y1="1" x2="{w - 48}" y2="1" stroke="{top_glint}" stroke-width="1" stroke-linecap="round"/>

    <circle cx="{cx:.1f}" cy="38" r="21" fill="#ffffff" stroke="url(#vhRim)" stroke-width="1"/>
    <image href="{leolion_uri}" x="{cx - 20:.1f}" y="18" width="40" height="40" clip-path="url(#vhLogo)" preserveAspectRatio="xMidYMid slice"/>

    <text x="{cx:.1f}" y="86" text-anchor="middle" font-family="{SANS}" font-size="21" font-weight="700" fill="{text_main}" letter-spacing="-0.3">Hey, I'm Leonard Haddad 👋</text>
    <text x="{cx:.1f}" y="108" text-anchor="middle" font-family="{SANS}" font-size="13" fill="{text_sub}">Software engineer from Israel, living in Germany</text>

    <rect x="26" y="124" width="{w - 52}" height="76" rx="13" fill="{pill_fill}" fill-opacity="{pill_op}" stroke="{pill_stroke}" stroke-width="1"/>
    <text x="{cx:.1f}" y="144" text-anchor="middle" font-family="{SANS}" font-size="11.5" font-style="italic" fill="{text_muted}">described by colleagues, clients, friends and family as</text>
    <text x="{cx:.1f}" y="166" text-anchor="middle" font-family="{MONO}" font-size="13.5" font-weight="600" fill="{code_1}">"a whole IT department - in one person."</text>
    <text x="{cx:.1f}" y="188" text-anchor="middle" font-family="{MONO}" font-size="14" font-weight="700" fill="{code_2}"><tspan fill="{bolt_color}">⚡</tspan> "Real-life Tony Stark" <tspan fill="{bolt_color}">⚡</tspan></text>
  </g>

  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="19.5" fill="none" stroke="url(#vhRim)" stroke-width="1"/>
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
    mark_svg: str,
) -> str:
    t = THEMES[theme_name]
    is_dark = theme_name == "dark"
    pad = 4
    inner_w = 360
    inner_h = 196
    w = inner_w + pad * 2
    h = inner_h + pad * 2
    cx = w / 2.0

    # Center tags horizontally with mobile-readable 12px mono typography
    tag_widths = [max(54, int(est_width(tag, 12.0) + 20)) for tag in tags]
    gap = 8
    total_tw = sum(tag_widths) + gap * max(0, len(tags) - 1)
    tx = cx - total_tw / 2.0

    glass_fill = "#ffffff" if is_dark else "#0f172a"
    glass_op = "0.05" if is_dark else "0.035"
    sheen_op = "0.065" if is_dark else "0.45"
    rim_col = "#ffffff" if is_dark else "#0f172a"
    rim_top = "0.22" if is_dark else "0.14"
    rim_bot = "0.08" if is_dark else "0.07"
    top_glint = "rgba(255,255,255,0.28)" if is_dark else "rgba(255,255,255,0.85)"

    tag_bg = "#ffffff" if is_dark else "#ffffff"
    tag_op = "0.06" if is_dark else "0.75"
    tag_stroke = "rgba(255,255,255,0.12)" if is_dark else "rgba(15,23,42,0.10)"

    tag_parts: list[str] = []
    for tag, tw in zip(tags, tag_widths):
        tag_parts.append(
            f'<rect x="{tx:.1f}" y="{pad + 154}" width="{tw}" height="26" rx="7" fill="{tag_bg}" fill-opacity="{tag_op}" stroke="{tag_stroke}" stroke-width="1"/>'
            f'<text x="{tx + tw / 2.0:.1f}" y="{pad + 171}" text-anchor="middle" font-family="{MONO}" font-size="12" fill="{t["text_sub"]}">{esc(tag)}</text>'
        )
        tx += tw + gap

    uid = re.sub(r"[^a-z0-9]", "", title.lower())[:10] + theme_name[0]

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none" role="img" aria-label="{esc(title)}">
  <defs>
    <linearGradient id="csh_{uid}" x1="{pad}" y1="{pad}" x2="{pad + 220}" y2="{pad + 145}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#ffffff" stop-opacity="{sheen_op}"/>
      <stop offset="55%" stop-color="#ffffff" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="crim_{uid}" x1="{pad}" y1="{pad}" x2="{pad}" y2="{pad + inner_h}" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="{rim_col}" stop-opacity="{rim_top}"/>
      <stop offset="100%" stop-color="{rim_col}" stop-opacity="{rim_bot}"/>
    </linearGradient>
    <clipPath id="cclip_{uid}">
      <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" rx="16"/>
    </clipPath>
  </defs>

  <g clip-path="url(#cclip_{uid})">
    <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" fill="{glass_fill}" fill-opacity="{glass_op}"/>
    <rect x="{pad}" y="{pad}" width="{inner_w}" height="{inner_h}" fill="url(#csh_{uid})"/>
    <line x1="{pad + 36}" y1="{pad + 1}" x2="{pad + inner_w - 36}" y2="{pad + 1}" stroke="{top_glint}" stroke-width="1" stroke-linecap="round"/>

    <g transform="translate({cx - 22:.1f}, {pad + 15})">{mark_svg}</g>

    <text x="{cx:.1f}" y="{pad + 82}" text-anchor="middle" font-family="{SANS}" font-size="18" font-weight="750" fill="{t['text']}">{esc(title)}</text>
    <text x="{cx:.1f}" y="{pad + 101}" text-anchor="middle" font-family="{MONO}" font-size="12.5" fill="{accent}">{esc(subtitle)}</text>

    <text x="{cx:.1f}" y="{pad + 123}" text-anchor="middle" font-family="{SANS}" font-size="13.5" fill="{t['text_sub']}">{esc(line1)}</text>
    <text x="{cx:.1f}" y="{pad + 141}" text-anchor="middle" font-family="{SANS}" font-size="13.5" fill="{t['text_muted']}">{esc(line2)}</text>

    {"".join(tag_parts)}
  </g>

  <rect x="{pad + 0.5}" y="{pad + 0.5}" width="{inner_w - 1}" height="{inner_h - 1}" rx="15.5" fill="none" stroke="url(#crim_{uid})" stroke-width="1"/>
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
                "Horváth.AI · ex-DLR & adesso",
                "Career timeline, academic papers,",
                "and 30+ open-source tools & scripts.",
                ["Portfolio", "Papers", "Tools"],
                blue,
            ),
            (
                "isratech",
                "isratech.software",
                "Founder & CEO · IsraTech",
                "AI integration, custom software,",
                "cloud systems & Citadel security.",
                ["AI", "Consulting", "Citadel"],
                green,
            ),
            (
                "glassdock",
                "glassdock.dev",
                f"Open Source · {gd_ver}",
                "Ad-free dark-glass TV launcher for",
                "Fire TV, Android TV & Google TV.",
                ["Kotlin", "Fire TV", "Android TV"],
                purple,
            ),
            (
                "projects",
                "More Builds & Research",
                f"{pub_repos} Public Repositories",
                "HP OfficeJet Proxy · SmellInspector",
                "File Transfer · RoboCup · RS3 Bot.",
                ["Python", "TypeScript", "C++"],
                amber,
            ),
        ]
        for key, title, sub, l1, l2, tags, accent in cards:
            (ASSETS_DIR / f"card-{key}-{theme_name}.svg").write_text(
                render_project_card(theme_name, title, sub, l1, l2, tags, accent, card_marks[key]),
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
