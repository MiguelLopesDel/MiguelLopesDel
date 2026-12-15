#!/usr/bin/env python3
"""Render an isometric contribution calendar and a 30-day activity graph as SVG."""
import json
import math
import os
import sys
from datetime import date
from urllib.error import HTTPError
from urllib.request import Request, urlopen

OWNER = os.environ.get("GITHUB_REPOSITORY_OWNER", "MiguelLopesDel")
OUT_3D = "assets/contrib-3d.svg"
OUT_ACTIVITY = "assets/activity-graph.svg"

# Theme
BG = "#0e1013"
BORDER = "#242833"
EMPTY = "#1c2028"
AMBER = "#f5a524"
TEAL = "#2dd4bf"
TEXT = "#e7e5e4"
MUTED = "#a8a29e"
DIM = "#6b7280"
SANS = 'font-family="Segoe UI, Ubuntu, Helvetica Neue, Arial, sans-serif"'
MONTHS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]

QUERY = """
query($login: String!) {
  user(login: $login) {
    contributionsCollection {
      contributionCalendar {
        totalContributions
        weeks { contributionDays { date contributionCount weekday } }
      }
    }
  }
}
"""


def fetch_calendar():
    token = os.environ.get("GITHUB_TOKEN")
    if not token:
        raise RuntimeError("GITHUB_TOKEN is required for the GraphQL API")
    body = json.dumps({"query": QUERY, "variables": {"login": OWNER}}).encode()
    req = Request(
        "https://api.github.com/graphql",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "contrib-charts-updater",
        },
    )
    try:
        with urlopen(req, timeout=30) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise RuntimeError(f"GraphQL failed: {exc.code} {exc.read().decode(errors='replace')}") from exc
    if payload.get("errors"):
        raise RuntimeError(f"GraphQL errors: {payload['errors']}")
    return payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]


def hex_to_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(rgb):
    return "#" + "".join(f"{max(0, min(255, round(c))):02x}" for c in rgb)


def mix(a, b, t):
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def shade(color, factor):
    return rgb_to_hex(tuple(c * factor for c in hex_to_rgb(color)))


def ramp(t):
    # Dark ember -> amber -> pale gold
    if t < 0.5:
        return mix("#5a3b0a", AMBER, t / 0.5)
    return mix(AMBER, "#ffe1a8", (t - 0.5) / 0.5)


def streaks(days):
    longest = current = run = 0
    for day in days:
        run = run + 1 if day["contributionCount"] > 0 else 0
        longest = max(longest, run)
    # Today may still be empty without breaking the streak
    tail = list(days)
    if tail and tail[-1]["contributionCount"] == 0:
        tail = tail[:-1]
    for day in reversed(tail):
        if day["contributionCount"] == 0:
            break
        current += 1
    return current, longest


def fmt(n):
    return f"{n:,}".replace(",", ".")


def render_3d(calendar):
    weeks = calendar["weeks"]
    days = [d for w in weeks for d in w["contributionDays"]]
    counts = sorted(d["contributionCount"] for d in days if d["contributionCount"] > 0)
    # Cap at the 95th percentile so a single huge day does not flatten the rest
    cap = counts[int(len(counts) * 0.95)] if counts else 1
    cap = max(cap, 1)

    a, b = 15.0, 6.0          # dimetric x/y step per cell
    max_h = 60.0
    inset = 0.1               # gap between towers, as a fraction of a cell
    ox, oy = 7 * a + 40, 120
    width = int(ox + len(weeks) * a + 40)
    height = int(oy + (len(weeks) + 7) * b + 40)

    def point(w, d, lift=0.0):
        return (ox + (w - d) * a, oy + (w + d) * b - lift)

    def poly(points, fill):
        coords = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        return f'<polygon points="{coords}" fill="{fill}"/>'

    cells = []
    for w, week in enumerate(weeks):
        for day in week["contributionDays"]:
            cells.append((w, day["weekday"], day["contributionCount"]))
    cells.sort(key=lambda c: (c[0] + c[1], c[0]))

    shapes = []
    for w, d, count in cells:
        if count == 0:
            h, color = 2.0, EMPTY
        else:
            t = min(math.log1p(count) / math.log1p(cap), 1.0)
            h, color = 4.0 + t * max_h, ramp(t)
        w0, w1, d0, d1 = w + inset, w + 1 - inset, d + inset, d + 1 - inset
        top = [point(w0, d0, h), point(w1, d0, h), point(w1, d1, h), point(w0, d1, h)]
        left = [point(w0, d1, h), point(w1, d1, h), point(w1, d1), point(w0, d1)]
        right = [point(w1, d0, h), point(w1, d1, h), point(w1, d1), point(w1, d0)]
        shapes.append(poly(left, shade(color, 0.62)))
        shapes.append(poly(right, shade(color, 0.42)))
        shapes.append(poly(top, color))

    current, longest = streaks(days)
    best = max(days, key=lambda d: d["contributionCount"])
    best_date = date.fromisoformat(best["date"])
    stats = [
        (fmt(calendar["totalContributions"]), "contribuições no último ano", AMBER),
        (f"{current} dias", "sequência atual", TEAL),
        (f"{longest} dias", "maior sequência", TEXT),
        (fmt(best["contributionCount"]), f"recorde em um dia ({best_date.day} {MONTHS[best_date.month - 1]})", TEXT),
    ]
    sx = width - 300
    stat_svg = []
    for i, (value, label, color) in enumerate(stats):
        y = 70 + i * 52
        stat_svg.append(f'<text x="{sx}" y="{y}" {SANS} font-size="26" font-weight="700" fill="{color}">{value}</text>')
        stat_svg.append(f'<text x="{sx}" y="{y + 18}" {SANS} font-size="13" fill="{MUTED}">{label}</text>')

    return "\n".join([
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="title desc">',
        '  <title id="title">Calendário 3D de contribuições</title>',
        f'  <desc id="desc">{calendar["totalContributions"]} contribuições no último ano; sequência atual de {current} dias.</desc>',
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" fill="{BG}" stroke="{BORDER}"/>',
        f'  <text x="32" y="46" {SANS} font-size="22" font-weight="700" fill="{AMBER}">Contribuições</text>',
        f'  <text x="32" y="70" {SANS} font-size="13" fill="{MUTED}">Últimos 12 meses</text>',
        "  <g>",
        *("    " + s for s in shapes),
        "  </g>",
        *("  " + s for s in stat_svg),
        "</svg>",
        "",
    ])


def render_activity(calendar, span=30):
    days = [d for w in calendar["weeks"] for d in w["contributionDays"]][-span:]
    values = [d["contributionCount"] for d in days]
    width, height = 1000, 320
    left, right, top, bottom = 56, 28, 84, 48
    plot_w, plot_h = width - left - right, height - top - bottom
    peak = max(values) or 1
    step = 10 ** max(0, len(str(peak)) - 1)
    y_max = math.ceil(peak / step) * step if peak > 4 else 4

    def xy(i, v):
        x = left + plot_w * i / (len(values) - 1)
        y = top + plot_h * (1 - v / y_max)
        return x, y

    pts = [xy(i, v) for i, v in enumerate(values)]
    # Smooth path with Catmull-Rom converted to cubic Bezier, clamped to the plot
    floor_y = top + plot_h
    path = f"M{pts[0][0]:.1f},{pts[0][1]:.1f}"
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i > 0 else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, min(floor_y, p1[1] + (p2[1] - p0[1]) / 6))
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, min(floor_y, p2[1] - (p3[1] - p1[1]) / 6))
        path += f" C{c1[0]:.1f},{c1[1]:.1f} {c2[0]:.1f},{c2[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
    area = path + f" L{pts[-1][0]:.1f},{floor_y} L{pts[0][0]:.1f},{floor_y} Z"

    grid = []
    for k in range(5):
        v = y_max * k / 4
        y = top + plot_h * (1 - k / 4)
        grid.append(f'<line x1="{left}" x2="{width - right}" y1="{y:.1f}" y2="{y:.1f}" stroke="{BORDER}" stroke-dasharray="{"0" if k == 0 else "3 5"}"/>')
        grid.append(f'<text x="{left - 12}" y="{y + 4:.1f}" {SANS} font-size="11" fill="{DIM}" text-anchor="end">{v:g}</text>')

    labels = []
    for i, day in enumerate(days):
        if i % 5 == 0 or i == len(days) - 1:
            d = date.fromisoformat(day["date"])
            x, _ = xy(i, 0)
            labels.append(f'<text x="{x:.1f}" y="{height - 20}" {SANS} font-size="11" fill="{DIM}" text-anchor="middle">{d.day} {MONTHS[d.month - 1]}</text>')

    dots = []
    for (x, y), v in zip(pts, values):
        if v:
            dots.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{BG}" stroke="{TEAL}" stroke-width="2"/>')

    total = sum(values)
    active = sum(1 for v in values if v)
    return "\n".join([
        f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="title desc">',
        f'  <title id="title">Atividade nos últimos {span} dias</title>',
        f'  <desc id="desc">{total} contribuições em {active} dos últimos {span} dias.</desc>',
        "  <defs>",
        '    <linearGradient id="fill" x1="0" x2="0" y1="0" y2="1">',
        f'      <stop offset="0" stop-color="{AMBER}" stop-opacity="0.35"/>',
        f'      <stop offset="1" stop-color="{AMBER}" stop-opacity="0"/>',
        "    </linearGradient>",
        "  </defs>",
        f'  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" fill="{BG}" stroke="{BORDER}"/>',
        f'  <text x="32" y="44" {SANS} font-size="22" font-weight="700" fill="{AMBER}">Atividade</text>',
        f'  <text x="32" y="66" {SANS} font-size="13" fill="{MUTED}">Últimos {span} dias · {fmt(total)} contribuições em {active} dias</text>',
        *("  " + g for g in grid),
        f'  <path d="{area}" fill="url(#fill)"/>',
        f'  <path d="{path}" stroke="{AMBER}" stroke-width="2.5" stroke-linejoin="round" fill="none"/>',
        *("  " + d for d in dots),
        *("  " + l for l in labels),
        "</svg>",
        "",
    ])


def write_if_changed(path, content):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as file:
            if file.read() == content:
                print(f"{path} is already up to date.")
                return
    with open(path, "w", encoding="utf-8") as file:
        file.write(content)
    print(f"Updated {path}.")


def main():
    calendar = fetch_calendar()
    write_if_changed(OUT_3D, render_3d(calendar))
    write_if_changed(OUT_ACTIVITY, render_activity(calendar))
    return 0


if __name__ == "__main__":
    sys.exit(main())
