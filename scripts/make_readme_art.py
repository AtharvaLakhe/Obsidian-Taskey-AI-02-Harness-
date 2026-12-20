"""Generate the animated README art: docs/assets/hero.svg and agentic-loop.svg.

Run from anywhere: python scripts/make_readme_art.py
"""
import math
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "assets"
OUT.mkdir(parents=True, exist_ok=True)

ABYSS, DEEP, CREAM, CORAL, SIGNAL, MIST = "#0d2a2e", "#123c40", "#fff6df", "#ff925f", "#3cc4b4", "#9dbcbc"
SANS = "'Segoe UI', 'Helvetica Neue', Arial, sans-serif"
SERIF = "Georgia, 'Times New Roman', serif"
PLANE = (f'<polygon points="14,0 -10,-9 -5,1" fill="{CREAM}"/>'
         f'<polygon points="14,0 -5,1 -3,9" fill="{CORAL}"/>')

# ---------------------------------------------------------------- hero
CX, CY, RX, RY = 850, 210, 215, 135
LOOP_S = 12
STAGES = ["Understand", "Recall", "Plan", "Act", "Monitor", "Evaluate", "Reflect", "Remember"]


def ellipse_points(n=4000):
    """Clockwise from the leftmost point, matching the path's direction."""
    pts = []
    for i in range(n + 1):
        t = math.pi + 2 * math.pi * i / n  # start at left, go over the top (screen y is down)
        pts.append((CX + RX * math.cos(t), CY + RY * math.sin(t)))
    lengths = [0.0]
    for a, b in zip(pts, pts[1:]):
        lengths.append(lengths[-1] + math.dist(a, b))
    return pts, lengths


pts, lengths = ellipse_points()
total = lengths[-1]
nodes = []
for k in range(len(STAGES)):
    target = total * k / len(STAGES)
    i = min(range(len(lengths)), key=lambda j: abs(lengths[j] - target))
    nodes.append(pts[i])

node_svg = []
for k, ((x, y), name) in enumerate(zip(nodes, STAGES)):
    dx, dy = (x - CX) / RX, (y - CY) / RY
    norm = math.hypot(dx, dy) or 1
    lx, ly = x + dx / norm * 30, y + dy / norm * 24 + 4
    anchor = "middle" if abs(dx) < 0.35 else ("start" if dx > 0 else "end")
    delay = LOOP_S * k / len(STAGES)
    node_svg.append(f'''
    <g class="node" style="animation-delay:{delay:.2f}s">
      <circle class="halo" cx="{x:.1f}" cy="{y:.1f}" r="16" style="animation-delay:{delay:.2f}s"/>
      <circle class="dot" cx="{x:.1f}" cy="{y:.1f}" r="7" style="animation-delay:{delay:.2f}s"/>
      <text class="stage" x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" style="animation-delay:{delay:.2f}s">{k + 1} {name}</text>
    </g>''')

ellipse_path = f"M {CX - RX},{CY} a {RX},{RY} 0 1,1 {2 * RX},0 a {RX},{RY} 0 1,1 {-2 * RX},0"
chips = ["Desktop agent", "Browser agent", "Email agent", "Travel team"]
chip_svg, cx = [], 64
for i, c in enumerate(chips):
    w = 22 + len(c) * 8.2
    chip_svg.append(f'<g class="chip" style="animation-delay:{0.5 + i * 0.12:.2f}s">'
                    f'<rect x="{cx:.0f}" y="262" width="{w:.0f}" height="34" rx="17"/>'
                    f'<text x="{cx + w / 2:.1f}" y="284" text-anchor="middle">{c}</text></g>')
    cx += w + 10

hero = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 420" width="1200" height="420" role="img" aria-label="Taskey: describe a goal and agents carry it out on your Windows desktop. A paper plane travels the eight-stage agentic loop.">
  <title>Taskey: a desktop agent harness for Windows</title>
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="{ABYSS}"/><stop offset="1" stop-color="{DEEP}"/>
    </linearGradient>
    <radialGradient id="glow" cx="0.5" cy="0.5" r="0.5">
      <stop offset="0" stop-color="{SIGNAL}" stop-opacity="0.22"/><stop offset="1" stop-color="{SIGNAL}" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
      <circle cx="1.5" cy="1.5" r="1.2" fill="{CREAM}" fill-opacity="0.06"/>
    </pattern>
    <clipPath id="card"><rect width="1200" height="420" rx="24"/></clipPath>
  </defs>
  <style>
    .lede {{ font: 400 21px {SANS}; fill: {MIST}; }}
    .word {{ font: 700 76px {SERIF}; fill: {CREAM}; letter-spacing: -1px; }}
    .meta {{ font: 500 13px {SANS}; fill: {MIST}; letter-spacing: .4px; }}
    .chip rect {{ fill: {CREAM}; fill-opacity: .04; stroke: {SIGNAL}; stroke-opacity: .55; }}
    .chip text {{ font: 600 14px {SANS}; fill: {CREAM}; }}
    .orbit {{ fill: none; stroke: {SIGNAL}; stroke-opacity: .45; stroke-width: 1.6; stroke-dasharray: 3 9; animation: flow 2.4s linear infinite; }}
    .dot {{ fill: {DEEP}; stroke: {SIGNAL}; stroke-width: 2; animation: lit {LOOP_S}s linear infinite; }}
    .halo {{ fill: {CORAL}; opacity: 0; transform-box: fill-box; transform-origin: center; animation: ping {LOOP_S}s ease-out infinite; }}
    .stage {{ font: 600 14px {SANS}; fill: {MIST}; animation: label {LOOP_S}s linear infinite; }}
    .core1 {{ font: 700 20px {SERIF}; fill: {CREAM}; }}
    .core2 {{ font: 400 13px {SANS}; fill: {MIST}; }}
    @keyframes flow {{ to {{ stroke-dashoffset: -24; }} }}
    @keyframes lit {{ 0%, 9% {{ fill: {CORAL}; stroke: {CORAL}; }} 14%, 100% {{ fill: {DEEP}; stroke: {SIGNAL}; }} }}
    @keyframes ping {{ 0% {{ opacity: .55; transform: scale(.4); }} 12% {{ opacity: 0; transform: scale(1.5); }} 100% {{ opacity: 0; }} }}
    @keyframes label {{ 0%, 9% {{ fill: {CREAM}; }} 14%, 100% {{ fill: {MIST}; }} }}
    @media (prefers-reduced-motion: reduce) {{
      .orbit, .dot, .halo, .stage {{ animation: none; }}
      .plane {{ display: none; }}
    }}
  </style>
  <g clip-path="url(#card)">
    <rect width="1200" height="420" fill="url(#bg)"/>
    <rect width="1200" height="420" fill="url(#grid)"/>
    <circle cx="{CX}" cy="{CY}" r="300" fill="url(#glow)"/>
  </g>

  <g class="intro">
    <rect x="64" y="62" width="64" height="64" rx="20" fill="{DEEP}" stroke="{CREAM}" stroke-opacity=".14"/>
    <g transform="translate(64,62) scale(1.333)">
      <path fill="{CREAM}" d="M6 24 40 8 24 42l-4-14z"/><path fill="{CORAL}" d="M40 8 20 28l4 14z"/>
    </g>
    <text class="word" x="146" y="120">Taskey</text>
  </g>
  <g class="intro" style="animation-delay:.2s">
    <text class="lede" x="64" y="186">Describe a goal. Agents carry it out</text>
    <text class="lede" x="64" y="216">on your Windows desktop.</text>
  </g>
  {"".join(chip_svg)}
  <text class="meta intro" style="animation-delay:1s" x="64" y="352">Gemini  ·  freefall  ·  browser-harness  ·  FastAPI  ·  React</text>

  <path id="orbit" class="orbit" d="{ellipse_path}"/>
  <text class="core1" x="{CX}" y="{CY - 4}" text-anchor="middle">The agentic loop</text>
  <text class="core2" x="{CX}" y="{CY + 18}" text-anchor="middle">runs until the goal is achieved</text>
  {"".join(node_svg)}
  <g class="plane">
    {PLANE}
    <animateMotion dur="{LOOP_S}s" repeatCount="indefinite" rotate="auto"><mpath href="#orbit"/></animateMotion>
  </g>
</svg>
'''
(OUT / "hero.svg").write_text(hero, encoding="utf-8")

# ---------------------------------------------------------------- agentic loop diagram
BOX = "box"


def box(x, y, w, h, title, sub="", cls=BOX, rx=10):
    t = f'<rect class="{cls}" x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}"/>'
    if sub:
        t += (f'<text class="t" x="{x + w / 2}" y="{y + h / 2 - 4}">{title}</text>'
              f'<text class="s" x="{x + w / 2}" y="{y + h / 2 + 14}">{sub}</text>')
    else:
        t += f'<text class="t" x="{x + w / 2}" y="{y + h / 2 + 5}">{title}</text>'
    return t


token_path = ("M 80 68 H 840 V 206 H 790 V 338 H 520 V 125 H 600 V 68 H 840 V 206 H 790 V 338 "
              "H 520 V 438 H 700")
loop = f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 500" width="1040" height="500" role="img" aria-label="Taskey's agentic loop. A goal is understood, similar past goals are recalled, Gemini plans, a safety gate checks risky actions, the desktop, browser or email agent acts, the result is monitored and evaluated. If not achieved Taskey plans the next turn, or reflects and retries when stuck. When achieved, the result is saved to memory and feeds the next similar goal.">
  <title>Taskey agentic loop</title>
  <defs>
    <marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{MIST}"/></marker>
    <marker id="b" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{SIGNAL}"/></marker>
    <marker id="c" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="{CORAL}"/></marker>
    <filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="4"/></filter>
  </defs>
  <style>
    .bg {{ fill: {ABYSS}; }}
    .box {{ fill: {DEEP}; stroke: {CREAM}; stroke-opacity: .16; stroke-width: 1.4; }}
    .agent {{ fill: {DEEP}; stroke: {SIGNAL}; stroke-width: 1.6; animation: breathe 3s ease-in-out infinite; }}
    .done {{ fill: {DEEP}; stroke: {CORAL}; stroke-width: 1.6; }}
    .group {{ fill: none; stroke: {CREAM}; stroke-opacity: .22; stroke-dasharray: 5 4; stroke-width: 1.3; }}
    .t {{ font: 600 14px {SANS}; fill: {CREAM}; text-anchor: middle; }}
    .s {{ font: 400 12px {SANS}; fill: {MIST}; text-anchor: middle; }}
    .gl {{ font: 600 13px {SANS}; fill: {CREAM}; }}
    .lab {{ font: 500 12px {SANS}; fill: {MIST}; }}
    .lab.hot {{ fill: {SIGNAL}; }}
    .lab.mem {{ fill: {CORAL}; }}
    .ln {{ fill: none; stroke: {MIST}; stroke-opacity: .8; stroke-width: 1.5; stroke-dasharray: 6 5; animation: flow 1.6s linear infinite; }}
    .ln.hot {{ stroke: {SIGNAL}; stroke-opacity: 1; stroke-width: 2; }}
    .ln.mem {{ stroke: {CORAL}; stroke-opacity: .85; }}
    .token {{ fill: {CORAL}; }}
    .trail {{ fill: {CORAL}; opacity: .5; }}
    @keyframes flow {{ to {{ stroke-dashoffset: -22; }} }}
    @keyframes breathe {{ 0%, 100% {{ stroke-opacity: .55; }} 50% {{ stroke-opacity: 1; }} }}
    @media (prefers-reduced-motion: reduce) {{
      .ln, .agent {{ animation: none; }}
      .tok {{ display: none; }}
    }}
  </style>
  <rect class="bg" width="1040" height="500" rx="20"/>

  {box(20, 40, 120, 56, "Your goal", rx=28)}
  {box(180, 40, 150, 56, "1 Understand", "goal router")}
  {box(370, 40, 150, 56, "2 Recall", "past goals + this run")}
  {box(560, 40, 150, 56, "3 Plan", "Gemini planner")}
  <polygon class="box" points="840,24 914,68 840,112 766,68"/>
  <text class="t" x="840" y="65">Safety gate</text><text class="s" x="840" y="82">risky action?</text>
  {box(940, 40, 90, 56, "You", "approve")}

  <line class="ln" x1="140" y1="68" x2="178" y2="68" marker-end="url(#a)"/>
  <line class="ln" x1="330" y1="68" x2="368" y2="68" marker-end="url(#a)"/>
  <line class="ln" x1="520" y1="68" x2="558" y2="68" marker-end="url(#a)"/>
  <line class="ln" x1="710" y1="68" x2="764" y2="68" marker-end="url(#a)"/>
  <line class="ln" x1="914" y1="68" x2="938" y2="68" marker-end="url(#a)"/>

  <rect class="group" x="545" y="150" width="485" height="100" rx="12"/>
  <text class="gl" x="560" y="170">4 Execute actions</text>
  {box(558, 178, 148, 56, "Desktop agent", "freefall: mouse, keys", "agent")}
  {box(716, 178, 148, 56, "Browser agent", "Chrome via CDP", "agent")}
  {box(874, 178, 148, 56, "Email agent", "Gmail compose, Send", "agent")}
  <line class="ln" x1="840" y1="112" x2="840" y2="148" marker-end="url(#a)"/>
  <text class="lab" x="832" y="136" text-anchor="end">safe, or Full permission</text>
  <line class="ln" x1="985" y1="96" x2="985" y2="148" marker-end="url(#a)"/>
  <text class="lab" x="977" y="136" text-anchor="end">approved</text>

  {box(180, 180, 150, 56, "7 Reflect", "retry or ask you")}
  {box(716, 310, 148, 56, "5 Monitor", "screen + page read")}
  <line class="ln" x1="790" y1="250" x2="790" y2="308" marker-end="url(#a)"/>

  <polygon class="box" points="520,294 602,338 520,382 438,338"/>
  <text class="t" x="520" y="335">6 Goal</text><text class="t" x="520" y="352">achieved?</text>
  <line class="ln" x1="716" y1="338" x2="604" y2="338" marker-end="url(#a)"/>

  <polyline class="ln hot" points="520,294 520,125 600,125 600,98" marker-end="url(#b)"/>
  <text class="lab hot" x="512" y="280" text-anchor="end">No: next turn</text>
  <line class="ln hot" x1="330" y1="208" x2="516" y2="208"/>
  <circle cx="520" cy="208" r="4.5" fill="{SIGNAL}"/>
  <text class="lab hot" x="425" y="200" text-anchor="middle">learn and adapt</text>
  <polyline class="ln" points="438,338 255,338 255,238" marker-end="url(#a)"/>
  <text class="lab" x="350" y="330" text-anchor="middle">stuck</text>

  {box(445, 410, 150, 56, "8 Remember", "saved to memory")}
  <line class="ln" x1="520" y1="382" x2="520" y2="408" marker-end="url(#a)"/>
  <text class="lab" x="528" y="400">Yes</text>
  {box(640, 410, 130, 56, "Goal achieved", cls="done", rx=28)}
  <line class="ln" x1="595" y1="438" x2="638" y2="438" marker-end="url(#a)"/>

  <polyline class="ln mem" points="445,448 140,448 140,125 445,125 445,98" marker-end="url(#c)"/>
  <text class="lab mem" x="292" y="440" text-anchor="middle">lessons for the next similar goal</text>

  <g class="tok">
    <circle class="trail" r="9" filter="url(#soft)">
      <animateMotion dur="14s" repeatCount="indefinite" path="{token_path}"/>
    </circle>
    <circle class="token" r="5.5">
      <animateMotion dur="14s" repeatCount="indefinite" path="{token_path}"/>
    </circle>
  </g>
</svg>
'''
(OUT / "agentic-loop.svg").write_text(loop, encoding="utf-8")
print("wrote", [p.name for p in OUT.iterdir()])
