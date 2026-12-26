"""Draws component-diagram.svg. Run: python component_diagram.py

Ball   = provided interface.  Socket = required interface.
"""
from pathlib import Path

INK, REUSED = "#1f2937", "#eef2f7"
out = []


def text(x, y, value, size=14, anchor="middle", weight="normal"):
    out.append(f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
               f'font-weight="{weight}" fill="{INK}">{value}</text>')


def line(x1, y1, x2, y2):
    out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{INK}" stroke-width="1.5"/>')


def box(x, y, w, h, name, kind="component", fill="#ffffff", title_y=None):
    out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}" '
               f'stroke="{INK}" stroke-width="1.5"/>')
    ty = title_y or y + h / 2 - 4
    text(x + w / 2, ty, f"«{kind}»", 15)
    text(x + w / 2, ty + 22, name, 19, weight="bold")


def ball(x, y):
    out.append(f'<circle cx="{x}" cy="{y}" r="7" fill="#ffffff" stroke="{INK}" stroke-width="1.5"/>')


def socket_above(x, y):
    """Half circle around the top of a ball at (x, y)."""
    out.append(f'<path d="M {x-12} {y} A 12 12 0 0 1 {x+12} {y}" fill="none" stroke="{INK}" stroke-width="1.5"/>')


def socket_below(x, y):
    """Open-ended socket at the end of a line that comes from above."""
    out.append(f'<path d="M {x-12} {y+12} A 12 12 0 0 1 {x+12} {y+12}" fill="none" stroke="{INK}" stroke-width="1.5"/>')


def joined(x, user_y, provider_y, name):
    """User (above) requires what the provider (below) provides."""
    y = (user_y + provider_y) / 2
    line(x, user_y, x, y - 12)
    socket_above(x, y)
    ball(x, y)
    line(x, y + 7, x, provider_y)
    text(x + 18, y + 5, name, 17, "start")


def required(x, y, name, below=False):
    line(x, y, x, y + 30)
    socket_below(x, y + 30)
    label(x, y, name, below)


def provided(x, y, name, below=False):
    line(x, y, x, y + 30)
    ball(x, y + 37)
    label(x, y, name, below)


def label(x, y, name, below):
    if below:
        text(x, y + 66, name, 17)
    else:
        text(x + 16, y + 44, name, 17, "start")


text(40, 40, "AI Course Assistant: component diagram", 22, "start", "bold")

# Our components
box(40, 80, 1740, 70, "Web app (Streamlit)")
box(40, 290, 190, 90, "Auth")
box(320, 290, 300, 90, "Ingestion")
box(700, 290, 420, 90, "Answer")
box(1260, 290, 190, 90, "Report")
box(1590, 290, 190, 90, "Notification")
box(560, 560, 190, 80, "Retriever")
box(790, 560, 180, 80, "LLM adapter")
box(1010, 540, 420, 160, "MCP tool servers", title_y=562)
box(1030, 610, 180, 70, "Calendar")
box(1230, 610, 180, 70, "Course files")

# Reused components
box(270, 560, 170, 80, "FastEmbed", "reused", REUSED)
box(500, 800, 150, 80, "Qdrant", "reused", REUSED)
box(690, 800, 150, 80, "pgvector", "reused", REUSED)
box(870, 800, 260, 80, "Groq / Ollama / Mistral", "reused", REUSED)

# Web app requires
joined(135, 150, 290, "ILogin")
joined(470, 150, 290, "IDocuments")
joined(910, 150, 290, "IAsk")
joined(1355, 150, 290, "IUsageReport")
joined(1685, 150, 290, "IAlerts")

# Between components
joined(590, 380, 560, "IIndex")
joined(730, 380, 560, "ISearch")
joined(880, 380, 560, "ILanguageModel")
joined(1060, 380, 540, "IMcpTools")
joined(590, 640, 800, "IVectorStore")
joined(742, 640, 800, "IVectorStore")
joined(925, 640, 800, "IChatApi")

# Report requires the events Answer publishes (horizontal)
line(1120, 335, 1183, 335)
ball(1190, 335)
out.append(f'<path d="M 1190 323 A 12 12 0 0 1 1190 347" fill="none" stroke="{INK}" stroke-width="1.5"/>')
line(1202, 335, 1260, 335)
text(1190, 312, "QuestionEvents", 17)

# Retriever requires embeddings (horizontal)
line(440, 600, 493, 600)
ball(500, 600)
out.append(f'<path d="M 500 588 A 12 12 0 0 1 500 612" fill="none" stroke="{INK}" stroke-width="1.5"/>')
line(512, 600, 560, 600)
text(500, 577, "IEmbedding", 17)

# Joined by name, to avoid crossing lines
provided(135, 380, "ITokenCheck")
required(340, 380, "ITokenCheck")
provided(480, 380, "DocumentEvents", below=True)
required(1095, 380, "ITokenCheck")
required(1300, 380, "ITokenCheck")
required(1602, 380, "ITokenCheck")
required(1748, 380, "DocumentEvents", below=True)
required(1320, 680, "IDocuments")

# Legend
text(1180, 785, "How to read this", 19, "start", "bold")
ball(1192, 812)
text(1215, 818, "Ball: an interface the component provides", 17, "start")
socket_below(1192, 834)
text(1215, 848, "Socket: an interface the component requires", 17, "start")
text(1180, 878, "Ball and socket with the same name are connected.", 17, "start")
text(1180, 904, "Events travel through Redis. Auth, Ingestion, Answer, Report", 17, "start")
text(1180, 930, "and Notification store their data in PostgreSQL (both reused).", 17, "start")

svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1840 960" width="1840" height="960" '
       f'font-family="Segoe UI, Arial, sans-serif"><rect width="1840" height="960" fill="#ffffff"/>'
       + "\n".join(out) + "</svg>")
Path(__file__).with_name("component-diagram.svg").write_text(svg, encoding="utf-8", newline="\n")
