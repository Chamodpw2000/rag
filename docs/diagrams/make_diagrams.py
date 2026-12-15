"""Builds ingestion_pipeline.svg and query_pipeline.svg in this folder (docs/diagrams).

Run from the repo root:   python docs/diagrams/make_diagrams.py
Then render PNGs with headless Edge (2x), e.g.
  msedge --headless --hide-scrollbars --force-device-scale-factor=2 --window-size=1640,700 \
         --screenshot=docs/diagrams/ingestion_pipeline.png docs/diagrams/ingestion_pipeline.svg
  (query_pipeline: --window-size=1860,1146)

Icons: icons/aws = AWS Architecture Icons (07/2026 package; AWS permits use in architecture diagrams).
       icons/brands = Simple Icons (CC0); OpenAI from simple-icons v13.21.0, the rest from v16.25.0.
"""
import sys, textwrap, base64, os
from html import escape as e

INK = "#232F3E"; MUTED = "#545B64"; ORANGE = "#ED7100"; BLUE = "#00A4A6"
C = dict(compute="#ED7100", storage="#7AA116", db="#C925D1", ml="#01A88D", queue="#E7157B",
         app="#545B64", git="#24292F", next="#000000")
TL, TS, MONO = 18, 17, 16  # line heights

# Official logos: AWS Architecture Icons (07/2026 package) and Simple Icons (CC0).
ICONS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")
ICON_FILES = {k: f"{ICONS}/aws/{k}.svg" for k in ['lambda', 'lambdafn', 's3', 's3bucket', 'aurora', 'bedrock', 'sqs', 'alarm', 'aurorapg', 'chat', 'documents', 'metrics', 'awscloud', 'region']}
BRAND = {"nextdotjs": "#000000", "fastapi": "#009688", "github": "#181717", "githubactions": "#2088FF",
         "vercel": "#000000", "openai": "#000000", "googlechrome": "#4285F4", "postgresql": "#4169E1", "markdown": "#000000"}


def _uri(key):
    if key in ICON_FILES:
        raw = open(ICON_FILES[key], encoding="utf-8").read()
    else:
        raw = open(f"{ICONS}/brands/{key}.svg", encoding="utf-8").read()
        raw = raw.replace("<svg ", f'<svg fill="{BRAND[key]}" ', 1)
    return "data:image/svg+xml;base64," + base64.b64encode(raw.encode()).decode()


class D:
    def __init__(s, w, h, title, sub):
        s.w, s.h, s.o = w, h, []
        s.A(f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Arial, Helvetica, sans-serif">
<defs>
<marker id="a" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 1 10 5 0 9z" fill="{INK}"/></marker>
<marker id="ao" viewBox="0 0 10 10" refX="10" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 1 10 5 0 9z" fill="{ORANGE}"/></marker>
</defs>
<rect width="{w}" height="{h}" fill="#fff"/>
<text x="32" y="42" font-size="22" font-weight="700" fill="{INK}">{e(title)}</text>
<text x="32" y="64" font-size="13" fill="{MUTED}">{e(sub)}</text>
<line x1="32" y1="76" x2="{w-32}" y2="76" stroke="#D5DBDB"/>''')

    def A(s, x): s.o.append(x)

    def group(s, x, y, w, h, label, color=INK, dash=None, tile=None, sub=None):
        d = f' stroke-dasharray="{dash}"' if dash else ""
        s.A(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="none" stroke="{color}" stroke-width="1.3"{d}/>')
        tx = x + 8
        if tile and tile.startswith("@"):
            k = tile[1:]
            pad = 0 if k in ICON_FILES else 3
            if pad:
                s.A(f'<rect x="{x}" y="{y}" width="26" height="26" fill="#fff" stroke="{color}" stroke-width="1"/>')
            s.A(f'<image x="{x+pad}" y="{y+pad}" width="{26-2*pad}" height="{26-2*pad}" href="{_uri(k)}"/>')
            tx = x + 34
        elif tile:
            s.A(f'<rect x="{x}" y="{y}" width="24" height="24" fill="{color}"/>'
                f'<text x="{x+12}" y="{y+16.5}" text-anchor="middle" font-size="11" font-weight="700" fill="#fff">{e(tile)}</text>')
            tx = x + 32
        s.A(f'<text x="{tx}" y="{y+17}" font-size="13" font-weight="700" fill="{color}">{e(label)}</text>')
        if sub:
            s.A(f'<text x="{tx}" y="{y+34}" font-size="12" fill="{MUTED}">{e(sub)}</text>')

    @staticmethod
    def card_h(title, subs=(), mono=()):
        return 10 + 24 + 10 + TL * len(title) + MONO * len(mono) + TS * len(subs) + 8

    def card(s, x, y, w, tile, color, title, subs=(), mono=(), h=None, note=None):
        h = h or s.card_h(title, subs, mono)
        s.A(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#fff" stroke="{INK}" stroke-width="1.2"/>')
        num = None
        if tile.startswith("@"):
            k, _, num = tile[1:].partition("|")
            s.A(f'<image x="{x+10}" y="{y+8}" width="32" height="32" href="{_uri(k)}"/>')
            if num:
                s.A(f'<rect x="{x+48}" y="{y+14}" width="{12+7*len(num)}" height="20" fill="{color}"/>'
                    f'<text x="{x+54+3.5*len(num)}" y="{y+28.5}" text-anchor="middle" font-size="12" font-weight="700" fill="#fff">{e(num)}</text>')
        else:
            s.A(f'<rect x="{x+10}" y="{y+10}" width="24" height="24" fill="{color}"/>'
                f'<text x="{x+22}" y="{y+26.5}" text-anchor="middle" font-size="{11 if len(tile) < 3 else 9}" font-weight="700" fill="#fff">{e(tile)}</text>')
        if note:
            s.A(f'<text x="{x+w-10}" y="{y+27}" text-anchor="end" font-size="12" font-weight="700" fill="{ORANGE}">({note})</text>')
        cy = y + 44 + 13
        for t in title:
            s.A(f'<text x="{x+10}" y="{cy}" font-size="14" font-weight="700" fill="{INK}">{e(t)}</text>'); cy += TL
        for t in mono:
            s.A(f'<text x="{x+10}" y="{cy}" font-family="Consolas, Courier New, monospace" font-size="12" fill="{INK}">{e(t)}</text>'); cy += MONO
        for t in subs:
            s.A(f'<text x="{x+10}" y="{cy}" font-size="12" fill="{MUTED}">{e(t)}</text>'); cy += TS
        return h

    def req(s, d): s.A(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="1.4" marker-end="url(#a)"/>')
    def ret(s, d): s.A(f'<path d="{d}" fill="none" stroke="{ORANGE}" stroke-width="1.6" stroke-dasharray="6 4" marker-end="url(#ao)"/>')
    def line(s, d): s.A(f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="1.4"/>')

    def num(s, x, y, n):
        s.A(f'<rect x="{x-10}" y="{y-10}" width="20" height="20" fill="{INK}"/>'
            f'<text x="{x}" y="{y+4.5}" text-anchor="middle" font-size="12" font-weight="700" fill="#fff">{n}</text>')

    def text(s, x, y, t, size=12, color=MUTED, anchor="start", weight="400", mono=False, italic=False):
        f = ' font-family="Consolas, Courier New, monospace"' if mono else ""
        i = ' font-style="italic"' if italic else ""
        s.A(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}" font-weight="{weight}"{f}{i}>{e(t)}</text>')

    def notes(s, x, y, w, items, cols=2, width=95):
        s.text(x, y, "Notes", 13, INK, weight="700")
        cw = w / cols; y0 = y + 22
        rows = (len(items) + cols - 1) // cols
        for i, (k, t) in enumerate(items):
            c, r = divmod(i, rows)
            yy = y0 + sum(0 for _ in range(1))  # placeholder
        heights = []
        for c in range(cols):
            yy = y0
            for k, t in items[c*rows:(c+1)*rows]:
                s.text(x + c*cw, yy, f"({k})", 12.5, ORANGE, weight="700")
                for ln in textwrap.wrap(t, width):
                    s.text(x + c*cw + 28, yy, ln, 12.5, INK); yy += 17
                yy += 8
            heights.append(yy)
        return max(heights)

    def save(s, path):
        s.A("</svg>")
        open(path, "w", encoding="utf-8").write("\n".join(s.o))


def ingestion(path):
    d = D(1640, 700, "Insurellm RAG — Ingestion pipeline",
          "How markdown documents become searchable chunks in PostgreSQL + pgvector")
    # GitHub
    d.group(24, 100, 240, 520, "GitHub", MUTED, dash="5 3", tile="@github")
    h1 = d.card(44, 150, 200, "@markdown", C["app"], [], ["commit and push to main"], mono=["knowledge-base/*.md"])
    gy = 330
    h2 = d.card(44, gy, 200, "@githubactions", C["git"], ["GitHub Actions"], ["OIDC · uploads changed,", "removes deleted"],
                mono=["sync-knowledge-base.yml"])
    d.req(f"M144 {150+h1} V{gy-4}")
    # AWS
    d.group(290, 88, 1326, 590, "AWS Cloud", INK, tile="@awscloud")
    d.group(306, 124, 1294, 538, "Region · us-east-1", BLUE, dash="6 4", tile="@region")
    sy = 160
    hs = d.card(330, sy, 190, "@s3", C["storage"], ["S3 bucket"], ["versioned · source of truth"])
    ey = 330
    he = d.card(330, ey, 190, "@s3bucket", C["storage"], ["S3 bucket event"], mono=["ObjectCreated /", "ObjectRemoved"])
    d.req(f"M244 {gy+h2/2} H287 V{sy+hs/2} H326")
    d.req(f"M425 {sy+hs} V{ey-4}")
    # Lambda group
    lx, ly, lw, lh = 560, 160, 790, 350
    d.group(lx, ly, lw, lh, "Lambda function for Ingestion", ORANGE, tile="@lambda",
            sub="insurellm-rag-ingest · Python 3.13 · arm64")
    r1 = 235
    steps = [("@s3|1", ["Read the file", "from S3"], []), ("@documents|2", ["Chunk + add", "context header"], []),
             ("@openai|3", ["Embed only", "changed chunks"], ["(OpenAI)"]), ("@aurorapg|4", ["Upsert; delete", "leftover chunks"], [])]
    ch = max(D.card_h(t, s) for _, t, s in steps)
    xs = [580, 772, 964, 1156]
    for (n, t, s_), x in zip(steps, xs):
        d.card(x, r1, 172, n, C["compute"], t, s_, h=ch)
    for a, b in zip(xs, xs[1:]):
        d.req(f"M{a+172} {r1+ch/2} H{b-2}")
    d.text(580, r1 - 8, "ObjectCreated", 12, ORANGE, weight="700", mono=True)
    r2 = r1 + ch + 46
    hr = d.card(580, r2, 300, "@aurorapg", C["db"], ["Delete the document's chunks"],
                mono=["DELETE FROM chunks", "WHERE doc_path = key"])
    d.text(580, r2 - 8, "ObjectRemoved", 12, ORANGE, weight="700", mono=True)
    d.line(f"M520 {ey+he/2} H542")
    d.req(f"M542 {ey+he/2} V{r1+ch/2} H578")
    d.req(f"M542 {ey+he/2} V{r2+hr/2} H578")
    # Aurora
    ax, ay = 1390, 250
    ha = d.card(ax, ay, 196, "@aurora", C["db"], ["PostgreSQL + pgvector"],
                ["Aurora Serverless v2", "chunks table with vector +", "full-text indexes",
                 "written via the RDS Data API"])
    d.req(f"M{1156+172} {r1+ch/2} H1360 V{ay+60} H{ax-2}")
    d.req(f"M880 {r2+hr/2} H1372 V{ay+ha-40} H{ax-2}")
    # failure path
    qy = ly + lh + 30
    hq = d.card(830, qy, 250, "@sqs", C["queue"], ["SQS queue + alarm"], ["2 retries, then failed event"])
    d.A(f'<image x="{830+48}" y="{qy+8}" width="32" height="32" href="{_uri("alarm")}"/>')
    d.A(f'<path d="M955 {ly+lh} V{qy-2}" fill="none" stroke="{C["queue"]}" stroke-width="1.4" stroke-dasharray="4 3" marker-end="url(#a)"/>')
    d.text(965, ly + lh + 19, "on failure", 11.5, C["queue"], weight="700")
    d.save(path)


def query(path):
    W = 1860
    lx, ly = 580, 330
    lw = W - 60 - lx
    py = 600
    _p1 = D.card_h(["Vector search"], ["top 20 by meaning", "pgvector · OpenAI", "embedding"])
    lh = py + 2 * _p1 + 24 + 50 - ly
    aws_bottom = ly + lh + 26
    ny = aws_bottom + 34
    d = D(W, ny + 170, "Insurellm RAG — Query pipeline",
          "How one chat message becomes a grounded answer, streamed back through the Lambda Web Adapter")
    cy = 160
    hb = d.card(24, cy, 200, "@googlechrome", C["app"], ["Chat UI (browser)"], ["chatbot_FE · rag-ui-cpw"])
    d.group(250, 112, 260, 200, "Vercel", MUTED, dash="5 3", tile="@vercel")
    hn = d.card(270, cy, 220, "@nextdotjs", C["next"], ["Next.js /api/chat"],
                ["Vercel · signs the request", "(SigV4) · keys stay", "server-side"])
    d.group(540, 88, W - 564, aws_bottom - 88, "AWS Cloud", INK, tile="@awscloud")
    d.group(556, 124, W - 596, aws_bottom - 140, "Region · us-east-1", BLUE, dash="6 4", tile="@region")
    ux = W - 380
    hu = d.card(ux, cy, 240, "@lambda", C["compute"], ["Lambda Function URL"],
                ["built-in HTTPS address", "AWS_IAM auth · RESPONSE_STREAM"])
    y1, y2 = cy + 34, cy + 62
    d.req(f"M224 {y1} H268"); d.ret(f"M268 {y2} H226")
    d.req(f"M490 {y1} H{ux-2}"); d.ret(f"M{ux-2} {y2} H492")
    mid = (490 + ux) / 2
    d.num(mid, y1 - 16, 1); d.text(mid + 16, y1 - 12, "signed POST", 12, INK)
    d.num(mid, y2 + 18, 6); d.text(mid + 16, y2 + 22, "streamed response", 12, ORANGE)

    # Lambda group
    # pipeline geometry first, to size the group
    px = lx + 20
    cols = [("@chat", C["app"], ["Question +", "chat history"], ["last 6 messages"], None, 130),
            ("@openai|1", C["compute"], ["Rewrite query"], ["gpt-4.1-mini ·", "temperature 0 ·", "skipped if no history"], "a", 175),
            ("PAIR", None, None, None, "b", 185),
            ("@metrics|3", C["compute"], ["RRF merge"], ["Reciprocal Rank Fusion", "k = 60 · best 25", "candidates"], "c", 185),
            ("@bedrock|4", C["ml"], ["Rerank (Bedrock)"], ["Cohere Rerank 3.5 ·", "best 8, max 2 per", "document"], "d", 180),
            ("@openai|5", C["compute"], ["Generate"], ["gpt-4.1-mini · question", "+ history + 8 chunks"], "e", 185)]
    gap = (lw - 40 - sum(c[5] for c in cols)) / (len(cols) - 1)
    pair_h1 = D.card_h(["Vector search"], ["top 20 by meaning", "pgvector · OpenAI", "embedding"])
    pair_h2 = D.card_h(["Keyword search"], ["top 20 by words", "Postgres full-text"])
    pair_h2 = pair_h1
    ph = pair_h1 + 24 + pair_h2
    sh = max(D.card_h(c[2], c[3]) for c in cols if c[0] != "PAIR")
    sy = py + (ph - sh) / 2
    d.group(lx, ly, lw, lh, "Lambda function", ORANGE, tile="@lambda", sub="insurellm-rag-chat · Python 3.13 · arm64")

    # adapter + fastapi
    ay = 390
    ha = d.card(ux, ay, 240, "@lambdafn", C["compute"], ["Lambda Web Adapter"],
                ["layer: invoke → plain HTTP request;", "streams the response back", "as it comes"], note="f")
    fx, fw = ux - 470, 250
    hf = d.card(fx, ay, fw, "@fastapi", C["app"], ["FastAPI app"], ["uvicorn on 127.0.0.1:8080", "(started by run.sh)"])
    d.req(f"M{ux+80} {cy+hu} V{ay-2}"); d.ret(f"M{ux+160} {ay-2} V{cy+hu+2}")
    ly2 = ay - 24
    d.num(ux + 80 - 18, ly2, 2); d.text(ux + 80 - 34, ly2 + 4, "invoke", 12, INK, anchor="end")
    d.num(ux + 160 + 18, ly2, 5); d.text(ux + 160 + 34, ly2 + 4, "response stream", 12, ORANGE)
    r1, r2 = ay + 30, ay + 64
    d.req(f"M{ux-2} {r1} H{fx+fw+2}"); d.ret(f"M{fx+fw+2} {r2} H{ux-2}")
    m2 = (fx + fw + ux) / 2
    d.text(m2 + 16, r1 - 9, "HTTP POST /chat/stream", 11.5, INK, anchor="middle", mono=True)
    d.num(fx + fw + 24, r1, 3); d.num(fx + fw + 24, r2, 4)
    d.text(m2, r2 + 24, "streamed SSE chunks", 12, ORANGE, anchor="middle")

    # pipeline row
    x = px; centers = []
    for tile, col, title, subs, note, w in cols:
        if tile == "PAIR":
            d.card(x, py, w, "@postgresql|2a", C["db"], ["Vector search"], ["top 20 by meaning", "pgvector · OpenAI", "embedding"], h=pair_h1)
            d.card(x, py + pair_h1 + 24, w, "@postgresql|2b", C["db"], ["Keyword search"], ["top 20 by words", "Postgres full-text"], h=pair_h2)
            d.text(x + w / 2, py + ph + 20, "one SQL query on Aurora", 12, MUTED, anchor="middle", italic=True)
            d.text(x + w - 2, py + ph + 20 + 0, "", 12)
            d.A(f'<text x="{x+w-8}" y="{py+27}" text-anchor="end" font-size="12" font-weight="700" fill="{ORANGE}">({note})</text>')
            centers.append((x, w, None))
        else:
            d.card(x, sy, w, tile, col, title, subs, h=sh, note=note)
            centers.append((x, w, tile))
        x += w + gap
    midy = sy + sh / 2
    for i in range(len(centers) - 1):
        (xa, wa, ta), (xb, wb, tb) = centers[i], centers[i + 1]
        if tb is None:
            j = xa + wa + gap / 2
            d.line(f"M{xa+wa} {midy} H{j}")
            d.req(f"M{j} {midy} V{py+pair_h1/2} H{xb-2}")
            d.req(f"M{j} {midy} V{py+pair_h1+24+pair_h2/2} H{xb-2}")
        elif ta is None:
            j = xa + wa + gap / 2
            d.line(f"M{xa+wa} {py+pair_h1/2} H{j} V{py+pair_h1+24+pair_h2/2} H{xa+wa}")
            d.req(f"M{j} {midy} H{xb-2}")
        else:
            d.req(f"M{xa+wa} {midy} H{xb-2}")
    # FastAPI -> question ; generate -> FastAPI (stream)
    qx, qw, _ = centers[0]
    d.req(f"M{fx+50} {ay+hf} V{ay+hf+40} H{qx+qw/2} V{sy-2}")
    gx, gw, _ = centers[-1]
    ry = ay + hf + 70
    d.ret(f"M{gx+gw/2} {sy} V{ry} H{fx+fw-50} V{ay+hf+2}")
    d.text(fx + fw - 40, ry - 8, "tokens stream out as they are generated → sources → [DONE]", 12, ORANGE)

    # legend + notes
    d.line(f"M32 {ny} H80"); d.text(88, ny + 4, "request", 12, INK)
    d.A(f'<path d="M170 {ny} H218" stroke="{ORANGE}" stroke-width="1.6" stroke-dasharray="6 4"/>')
    d.text(226, ny + 4, "streamed response (SSE): answer tokens → sources → [DONE]", 12, INK)
    d.num(640, ny, 1); d.text(656, ny + 4, "…", 12, INK); d.num(680, ny, 6)
    d.text(698, ny + 4, "order of one request’s round trip", 12, INK)
    d.notes(32, ny + 36, W - 64, [
        ("a", "Rewrite: converts a follow-up into a standalone query using the history: “how much is it?” → “How much is Bizllm?”"),
        ("b", "Search: vector search is weak on specific identifiers such as names. Keyword search is weak on word meanings. Running both covers each other’s blind spot."),
        ("c", "RRF: combines several ranked lists into one, using only each chunk’s position: score = Σ 1 / (60 + rank)."),
        ("d", "Rerank: reads the question and each chunk together, so it judges relevance better than either search alone."),
        ("e", "Generate: answers only from the 8 passages and cites them as [n]; says it doesn’t know when they don’t contain the answer."),
        ("f", "Web Adapter: lets an ordinary FastAPI app run unchanged inside Lambda, and passes its streamed output straight through the Function URL."),
    ], cols=2, width=118)
    d.save(path)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    ingestion(out + "/ingestion_pipeline.svg")
    query(out + "/query_pipeline.svg")
