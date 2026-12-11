"""A small shop front for the demo service, so an outage is visible as a user would see it.

Every product listing needs the backend. Outcomes are counted here, on the user's
side, so requests still count as failed when no backend pod is running at all.
"""
import os
import urllib.error
import urllib.request

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest

BACKEND = os.getenv("BACKEND_URL", "http://demo-app:8000")
REQUESTS = Counter("store_requests_total", "Product listing requests as users see them", ["status"])
for outcome in ("ok", "failed"):
    REQUESTS.labels(outcome)  # Export both series from the start, at zero.

PRODUCTS = [
    {"name": "Engineering notebook", "detail": "200 pages, ruled", "price": 120},
    {"name": "Scientific calculator", "detail": "240 functions", "price": 895},
    {"name": "Lab coat", "detail": "Cotton, all sizes", "price": 450},
    {"name": "Drawing instrument set", "detail": "12 pieces", "price": 320},
    {"name": "USB flash drive", "detail": "64 GB", "price": 399},
    {"name": "College backpack", "detail": "30 litres", "price": 1150},
]

app = FastAPI(title="Campus Store")


@app.get("/api/products")
def products():
    try:
        with urllib.request.urlopen(f"{BACKEND}/work?iterations=1000", timeout=3) as reply:
            reply.read()
    except (urllib.error.URLError, OSError):
        REQUESTS.labels("failed").inc()
        return JSONResponse({"available": False}, status_code=503)
    REQUESTS.labels("ok").inc()
    return {"available": True, "products": PRODUCTS}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/")
def home():
    return HTMLResponse(PAGE)


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Campus Store</title>
<style>
  body { margin: 0; font: 16px/1.5 "Segoe UI", system-ui, sans-serif; background: #f6f4fb; color: #1d1733; }
  header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px;
           padding: 18px 32px; background: #3b2a7a; color: #fff; }
  header h1 { margin: 0; font-size: 1.5rem; }
  #state { padding: 6px 14px; border-radius: 20px; background: #666; font-weight: 600; }
  #state.up { background: #0b7a45; }
  #state.down { background: #b3261e; }
  main { max-width: 1100px; margin: 0 auto; padding: 28px 24px; }
  #grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 18px; }
  article { background: #fff; border-radius: 10px; padding: 20px; border: 1px solid #e4dff2; }
  article h2 { margin: 0; font-size: 1.1rem; }
  article p { margin: 4px 0 14px; color: #635d78; }
  .row { display: flex; justify-content: space-between; align-items: center; }
  button { border: 0; border-radius: 6px; padding: 8px 14px; background: #3b2a7a; color: #fff; cursor: pointer; }
  #outage { text-align: center; padding: 70px 24px; background: #fff; border: 2px solid #b3261e; border-radius: 12px; }
  #outage h2 { margin: 0 0 8px; color: #b3261e; font-size: 2rem; }
  footer { text-align: center; color: #635d78; padding: 24px; font-size: .9rem; }
  [hidden] { display: none !important; }
</style>
</head>
<body>
<header><h1>Campus Store</h1><span id="state">Connecting</span></header>
<main>
  <section id="outage" role="alert" hidden>
    <h2>Service temporarily unavailable</h2>
    <p>We are unable to load the catalogue at present. This page will refresh automatically once the service is restored.</p>
    <p id="since"></p>
  </section>
  <section id="grid" aria-live="polite"></section>
</main>
<footer>Demonstration application for the self-healing infrastructure project, Group B07. No orders are processed.</footer>
<script>
let down = null;
let drawn = false;
const el = (tag, text) => { const node = document.createElement(tag); if (text) node.textContent = text; return node; };

function show(products) {
  if (drawn) return;
  drawn = true;
  document.getElementById("grid").replaceChildren(...products.map((item) => {
    const card = el("article"), row = el("div"), button = el("button", "Add to cart");
    row.className = "row";
    button.onclick = () => { button.textContent = "Added"; };
    row.append(el("strong", "\\u20B9" + item.price), button);
    card.append(el("h2", item.name), el("p", item.detail), row);
    return card;
  }));
}

async function check() {
  let data = null;
  try {
    const reply = await fetch("/api/products", { signal: AbortSignal.timeout(4000) });
    if (reply.ok) data = await reply.json();
  } catch (error) { data = null; }
  const state = document.getElementById("state");
  if (data) {
    show(data.products);
    down = null;
  } else if (!down) {
    down = new Date();
  }
  state.textContent = data ? "Online" : "Unavailable";
  state.className = data ? "up" : "down";
  document.getElementById("grid").hidden = !data;
  document.getElementById("outage").hidden = Boolean(data);
  document.getElementById("since").textContent = down ? "Unavailable since " + down.toLocaleTimeString() : "";
  setTimeout(check, 1500);
}
check();
</script>
</body>
</html>
"""
