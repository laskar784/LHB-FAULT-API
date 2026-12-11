import hashlib
import json
import math
import os
import re
from fastapi import FastAPI, Response
from fastapi.responses import FileResponse, HTMLResponse
from starlette.middleware.gzip import GZipMiddleware

app = FastAPI(title="LHB SBC S1 Electrical Fault API")
# বড় তথ্য ছোট করে পাঠানো (ফোনে তাড়াতাড়ি নামে)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# তিনটে ভাষার ফাইল পড়া (bn = বাংলা, en = English, hi = हिंदी)
LANGS = ["bn", "en", "hi"]
data = {}
for lang in LANGS:
    with open(f"faults_{lang}.json", encoding="utf-8") as f:
        data[lang] = {x["id"]: x for x in json.load(f)}

ids = list(data["en"].keys())


def entry(lang, i):
    # অনুবাদ না থাকলে ইংরেজি এন্ট্রি দেখানো হবে (আগে en ফাইলে যোগ হয়, পরে bn/hi)
    return data[lang].get(i, data["en"][i])


# খোঁজার জন্য: প্রতিটা এন্ট্রির তিন ভাষার লেখা একসাথে, যাতে যে ভাষাতেই লিখুক মিলে যায়
search_text = {}
title_text = {}
for i in ids:
    search_text[i] = " ".join(json.dumps(entry(l, i), ensure_ascii=False) for l in LANGS).lower()
    title_text[i] = " ".join(entry(l, i)["fault"] for l in LANGS).lower()

WARNING = {
    "bn": "অফিসিয়াল ড্রয়িং, ম্যানুয়াল ও সেফটি নিয়ম অবশ্যই অনুসরণ করুন। 750V/415V এ কাজের আগে আইসোলেশন ও আর্থিং বাধ্যতামূলক।",
    "en": "Always follow the official drawing, manual and safety rules. Isolation and earthing are mandatory before working on 750V/415V.",
    "hi": "आधिकारिक ड्रॉइंग, मैनुअल और सुरक्षा नियमों का पालन अवश्य करें। 750V/415V पर काम से पहले आइसोलेशन और अर्थिंग अनिवार्य है।",
}
NOT_FOUND = {"bn": "উত্তর পাওয়া যায়নি", "en": "No answer found", "hi": "उत्तर नहीं मिला"}


# খোঁজায় যে সাধারণ শব্দগুলো বাদ যাবে (এগুলো প্রায় সব এন্ট্রিতে থাকে, তাই ভুল ফল আনে)
STOP_WORDS = {
    # বাংলা
    "না", "নেই", "নাই", "হচ্ছে", "হচ্ছেনা", "হয়", "হলে", "করছে", "কাজ", "কি", "কী", "কেন", "আর", "ও", "এর", "এ", "যে", "আছে",
    # हिंदी
    "नहीं", "नही", "ना", "रहा", "रही", "रहे", "है", "हो", "हैं", "क्या", "क्यों", "का", "की", "के", "में", "और", "से", "कर",
    # English
    "not", "no", "is", "are", "the", "a", "an", "of", "in", "on", "to", "and", "or", "why", "what", "working", "does", "do", "getting", "coming",
    # "চলছে / चल" = working, এটাও প্রায় সব জায়গায় থাকে
    "চলছে", "চলে", "चल", "चलता",
}

# একই জিনিসের তিন ভাষার নাম: যেকোনো একটা লিখলে বাকিগুলোও খুঁজবে
SAME_WORDS = [
    {"ac", "এসি", "एसी"},
    {"light", "lights", "লাইট", "लाइट"},
    {"water", "জল", "পানি", "पानी"},
    {"battery", "ব্যাটারি", "बैटरी"},
]


def _variants(w):
    for group in SAME_WORDS:
        if w in group:
            return group
    return {w}


N_ENTRIES = len(ids)


def _matches(w, text):
    # ইংরেজি/নম্বর (যেমন AC, S1F160, 330417): পুরো শব্দ মেলাতে হবে,
    # নইলে "ac" খুঁজলে "contact", "acc" এসবেও মিলে যায়।
    # বাংলা/হিন্দি শব্দ: শব্দের ভেতরে মিললেও চলবে (ব্যাটারি -> ব্যাটারির)।
    if w.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", text) is not None
    return w in text


def _matches_any(w, text):
    return any(_matches(v, text) for v in _variants(w))


def _query_words(q):
    return [w for w in re.split(r"[\s,;?!।]+", q.lower()) if w]


def _phrase_in(a, b, text):
    # দুটো শব্দ পাশাপাশি আছে কিনা (যেমন "এসি চলছে", "not working")
    return any(f"{x} {y}" in text for x in _variants(a) for y in _variants(b))


@app.get("/ask")
def ask(q: str, lang: str = "bn"):
    if lang not in LANGS:
        lang = "bn"
    words = _query_words(q)
    useful = [w for w in words if w not in STOP_WORDS] or words
    # কোন এন্ট্রিতে কোন শব্দ মেলে
    hits = {w: {i for i in ids if _matches_any(w, search_text[i])} for w in useful}
    # যে শব্দ কম এন্ট্রিতে থাকে, তার গুরুত্ব বেশি ("হট কেস" বেশি, "চলছে" কম)
    weight = {w: math.log((N_ENTRIES + 1) / (len(hits[w]) + 1)) + 0.1 for w in useful}
    pairs = list(zip(words, words[1:]))
    results = []
    for i in ids:
        score = 0.0
        for w in useful:
            if i in hits[w]:
                score += weight[w] * (3 if _matches_any(w, title_text[i]) else 1)
        if score <= 0:
            continue
        # প্রশ্নের শব্দগুলো শিরোনামে পাশাপাশি থাকলে বাড়তি নম্বর
        for x, y in pairs:
            if _phrase_in(x, y, title_text[i]):
                score += 2 * (weight.get(x, 0) + weight.get(y, 0)) + 1
        results.append((score, i))
    results.sort(key=lambda r: r[0], reverse=True)
    # সেরা ফলের তুলনায় অনেক কম মিল থাকলে বাদ (বাড়তি ভুল ফল কমাতে)
    if results:
        best = results[0][0]
        results = [r for r in results if r[0] >= best * 0.3]
    top = [entry(lang, i) for _, i in results[:5]]
    if top:
        return {"found": True, "count": len(results), "answers": top, "warning": WARNING[lang]}
    return {"found": False, "message": NOT_FOUND[lang], "warning": WARNING[lang]}


# ---------- বিষয়ের ভাগ (সব বিষয় পাতায় আইকন দিয়ে দেখানোর জন্য) ----------
CATEGORY_ORDER = ["ht", "bat", "ac", "light", "l415", "water", "pantry", "pc", "other", "info"]


def _category(i):
    p = i.split("-")
    head = p[1] if p[0] == "MAN" else p[0]
    if head in ("INFO", "TB", "UF"):
        return "info"
    if head in ("HV", "MMR", "TRF", "SBC", "HOG", "PROT", "LMS", "EXT"):
        return "ht"
    if head in ("BAT", "DC", "REBC"):
        return "bat"
    if head in ("AC", "ACC") or i.startswith("AC-"):
        return "ac"
    if head == "LT":
        return "light"
    if head in ("415", "EXF", "INS"):
        return "l415"
    if head in ("WP", "SAN"):
        return "water"
    if head in ("PAN", "PNT"):
        return "pantry"
    if head == "PC":
        return "pc"
    return "other"


CATEGORY = {i: _category(i) for i in ids}


@app.get("/list")
def list_all(lang: str = "bn"):
    if lang not in LANGS:
        lang = "bn"
    return [{"id": i, "sheet": entry(lang, i).get("sheet"), "system": entry(lang, i)["system"], "cat": CATEGORY[i]} for i in ids]


# ---------- ফোনে রেখে দেওয়ার জন্য সব তথ্য একসাথে (নেট ছাড়াও খোঁজা চলবে) ----------
# পাতাটা এই তথ্য একবার নামিয়ে ফোনে রেখে দেয়, তারপর ফোনেই খোঁজে (একই নিয়মে)।
# তথ্য বদলালে DATA_V বদলায়, তাই ফোন নতুন তথ্য আবার নামায়।
_payload = json.dumps(
    {
        "ids": ids,
        "langs": {l: data[l] for l in LANGS},
        "stop": sorted(STOP_WORDS),
        "same": [sorted(g) for g in SAME_WORDS],
        "cat": CATEGORY,
        "warning": WARNING,
        "notfound": NOT_FOUND,
    },
    ensure_ascii=False,
    separators=(",", ":"),
)
DATA_V = hashlib.sha1(_payload.encode("utf-8")).hexdigest()[:10]


@app.get("/data")
def all_data():
    return Response(
        content=_payload,
        media_type="application/json",
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )


# ---------- ফোনে অ্যাপের মতো বসানোর ফাইল (manifest, service worker, আইকন) ----------
MANIFEST = {
    "name": "LHB Fault Finder",
    "short_name": "LHB Fault",
    "description": "LHB কোচের বৈদ্যুতিক ফল্ট খোঁজা – বাংলা, English, हिंदी",
    "start_url": "/",
    "scope": "/",
    "display": "standalone",
    "background_color": "#0d47a1",
    "theme_color": "#1565c0",
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
    ],
}


@app.get("/manifest.webmanifest")
def manifest():
    return Response(content=json.dumps(MANIFEST, ensure_ascii=False), media_type="application/manifest+json")


# service worker: পাতা আর তথ্য ফোনে রেখে দেয়, নেট না থাকলে সেখান থেকে দেখায়
SW_JS = r"""
const C = "lhb-ff-v1";
self.addEventListener("install", e => {
  self.skipWaiting();
  e.waitUntil(caches.open(C).then(c => c.addAll(["/", "/manifest.webmanifest", "/icon-192.png"])).catch(() => {}));
});
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", e => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname === "/data") {
    // তথ্য: ফোনে থাকলে সেখান থেকেই (নতুন সংস্করণ এলে আগেরটা মুছে দেয়)
    e.respondWith(caches.open(C).then(async c => {
      const hit = await c.match(e.request);
      if (hit) return hit;
      const r = await fetch(e.request);
      if (r.ok) {
        await c.put(e.request, r.clone());
        for (const k of await c.keys()) {
          const ku = new URL(k.url);
          if (ku.pathname === "/data" && ku.search !== u.search) c.delete(k);
        }
      }
      return r;
    }));
    return;
  }
  if (u.pathname === "/" || u.pathname === "/manifest.webmanifest" || u.pathname.endsWith(".png")) {
    // পাতা: ফোনে রাখা কপি সঙ্গে সঙ্গে দেখায়, পেছনে নতুনটা এনে রাখে
    const key = u.pathname;
    const net = fetch(e.request).then(async r => {
      if (r.ok) { const c = await caches.open(C); await c.put(key, r.clone()); }
      return r;
    });
    e.waitUntil(net.catch(() => {}));
    e.respondWith(caches.match(key).then(hit => hit || net));
  }
});
"""


@app.get("/sw.js")
def service_worker():
    return Response(content=SW_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})


_HERE = os.path.dirname(os.path.abspath(__file__))


@app.get("/icon-192.png")
def icon_192():
    return FileResponse(os.path.join(_HERE, "icon-192.png"), media_type="image/png")


@app.get("/icon-512.png")
def icon_512():
    return FileResponse(os.path.join(_HERE, "icon-512.png"), media_type="image/png")


@app.get("/apple-touch-icon.png")
def apple_icon():
    return FileResponse(os.path.join(_HERE, "apple-touch-icon.png"), media_type="image/png")


# ---------- ব্রাউজারে খোঁজার পাতা ----------
PAGE = r"""<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>LHB Fault Finder</title>
<meta name="theme-color" content="#1565c0">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="icon" href="/icon-192.png">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
<meta name="apple-mobile-web-app-capable" content="yes">
<script>
 // রাতের রং: আগে বেছে রাখা থাকলে সেটা, নইলে ফোনের সেটিং
 (function(){var t=localStorage.getItem("theme");if(!t)t=matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light";document.documentElement.dataset.theme=t})();
</script>
<style>
 :root{--blue:#1565c0;--blue2:#0d47a1;--bg:#f3f6fb;--card:#fff;--ink:#16202c;--mute:#5d6777;--line:#d9e0ea;
  --chip:#e3edfd;--chipink:#0f4fa8;--ok:#e6f4ea;--okink:#14532d;--warn:#fff3e0;--warnb:#e65100;--mark:#ffe066;--markink:#16202c;
  --cause:#fdecea;--causeb:#c62828;--check:#e8f0fe;--checkb:#1565c0;--shadow:rgba(13,71,161,.16);--head1:#1e88e5;--head2:#0d47a1}
 [data-theme=dark]{--bg:#0e131a;--card:#18202b;--ink:#eef2f7;--mute:#a1acbb;--line:#2b3543;
  --chip:#1c3150;--chipink:#a9cbff;--ok:#132a19;--okink:#b5e3bd;--warn:#2e2111;--warnb:#ffa040;--mark:#ffd43b;--markink:#111;
  --cause:#33191b;--causeb:#ef5350;--check:#14243b;--checkb:#64a8ff;--shadow:rgba(0,0,0,.45);--head1:#123e78;--head2:#0a2650}
 *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
 body{margin:0;font-family:system-ui,-apple-system,"Segoe UI","Noto Sans Bengali","Noto Sans Devanagari",sans-serif;background:var(--bg);color:var(--ink);font-size:17px}
 header{background:linear-gradient(135deg,var(--head1),var(--head2));color:#fff;padding:18px 0 60px}
 .wrap{max-width:860px;margin:0 auto;padding:0 14px}
 .top{display:flex;align-items:center;gap:10px}
 header h1{margin:0;font-size:23px;font-weight:800;flex:1;letter-spacing:.2px}
 header p{margin:6px 0 0;opacity:.9;font-size:15px}
 .hbtn{min-width:48px;height:48px;border-radius:14px;border:1px solid rgba(255,255,255,.35);background:rgba(255,255,255,.14);color:#fff;font-size:20px;cursor:pointer;padding:0 12px}
 .hbtn.txt{font-size:15px;font-weight:700}
 .search{margin-top:-44px;background:var(--card);border-radius:18px;padding:14px;box-shadow:0 8px 24px var(--shadow)}
 .bar{display:flex;gap:8px;flex-wrap:wrap}
 .inbox{flex:1;min-width:200px;display:flex;align-items:center;border:2px solid var(--line);border-radius:14px;background:var(--card)}
 .inbox:focus-within{border-color:var(--blue)}
 .inbox input{flex:1;min-width:0;height:54px;padding:0 14px;font-size:18px;border:none;outline:none;background:transparent;color:var(--ink)}
 .mic{width:54px;height:54px;border:none;background:none;font-size:24px;cursor:pointer;border-radius:12px}
 .mic.rec{background:#e53935;animation:pulse 1s infinite}
 @keyframes pulse{50%{opacity:.55}}
 select{height:54px;padding:0 12px;font-size:17px;border-radius:14px;border:2px solid var(--line);background:var(--card);color:var(--ink)}
 .go{height:54px;padding:0 22px;font-size:18px;border-radius:14px;border:none;background:var(--blue);color:#fff;font-weight:700;cursor:pointer}
 .go:active{transform:scale(.97)}
 .chips{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
 .chip{font-size:15px;padding:10px 14px;min-height:44px;border-radius:999px;background:var(--chip);color:var(--chipink);border:none;cursor:pointer;font-weight:600}
 .tabs{display:flex;gap:8px;margin:16px 0 4px}
 .tab{flex:1;height:50px;border-radius:14px;border:2px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer;font-size:17px;font-weight:600}
 .tab.on{background:var(--blue);color:#fff;border-color:var(--blue)}
 .net{background:var(--warn);border-left:5px solid var(--warnb);border-radius:12px;padding:10px 14px;margin-top:12px;font-size:15px}
 .count{font-size:14px;color:var(--mute);margin:14px 4px 0}
 .card{background:var(--card);border-radius:18px;padding:16px;margin:12px 0;box-shadow:0 2px 8px var(--shadow);border-top:6px solid var(--blue)}
 .card h2{font-size:19px;margin:0 0 8px;line-height:1.35}
 .badges{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:6px}
 .badge{font-size:13px;padding:4px 10px;border-radius:999px;background:var(--bg);color:var(--mute);border:1px solid var(--line)}
 .badge.id{background:var(--chip);color:var(--chipink);font-weight:700;border-color:transparent}
 .box{border-radius:14px;padding:4px 14px 8px;margin-top:10px}
 .box.cause{background:var(--cause);border-left:5px solid var(--causeb)}
 .box.check{background:var(--check);border-left:5px solid var(--checkb)}
 .box h3{font-size:16px;margin:10px 0 2px}
 .remedy{background:var(--ok);color:var(--okink);border-left:5px solid #2e7d32;border-radius:14px;padding:12px 14px;font-size:16px;margin-top:10px;line-height:1.5}
 details.more{border-top:1px solid var(--line);margin-top:10px}
 details.more summary{cursor:pointer;font-weight:700;font-size:16px;list-style:none;padding:14px 2px;color:var(--chipink)}
 summary::-webkit-details-marker{display:none}
 details.more summary:before{content:"▸ "}
 details.more[open] summary:before{content:"▾ "}
 ul{margin:6px 0 0;padding-left:22px}
 li{margin:7px 0;line-height:1.55;font-size:16px}
 mark{background:var(--mark);color:var(--markink);border-radius:4px;padding:0 2px;font-weight:700}
 .verify{font-size:13px;color:var(--mute);margin-top:12px}
 .warn{background:var(--warn);border-left:5px solid var(--warnb);padding:12px 14px;border-radius:14px;font-size:15px;margin-top:14px}
 .empty{text-align:center;color:var(--mute);padding:40px 10px;font-size:17px}
 details.cat{background:var(--card);border-radius:16px;margin:10px 0;box-shadow:0 1px 4px var(--shadow);overflow:hidden}
 details.cat summary{list-style:none;display:flex;align-items:center;gap:12px;padding:14px 16px;min-height:62px;cursor:pointer;font-size:18px;font-weight:700}
 details.cat summary .ci{font-size:26px;width:36px;text-align:center}
 details.cat summary .cn{margin-left:auto;font-size:14px;color:var(--mute);background:var(--bg);border-radius:999px;padding:3px 10px}
 .sys{padding:14px 16px;display:flex;justify-content:space-between;gap:10px;align-items:center;cursor:pointer;border-top:1px solid var(--line);min-height:56px}
 .sys:active{background:var(--chip)}
 .sys b{font-size:13px;color:var(--chipink);white-space:nowrap}
 .sys span{font-size:16px}
 .center{text-align:center}
 footer{text-align:center;font-size:13px;color:var(--mute);padding:24px 0 40px;line-height:1.6}
 .credit{font-size:15px;color:var(--ink);margin-bottom:6px}
 .toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:#222;color:#fff;padding:12px 18px;border-radius:12px;font-size:15px;z-index:9}
 @media (max-width:560px){header h1{font-size:20px}.inbox{flex:1 1 100%}select{flex:1 1 40%}.go{flex:1 1 50%}}
</style></head><body>
<header><div class="wrap">
 <div class="top"><h1>⚡ LHB Fault Finder</h1>
  <button class="hbtn txt" id="install" hidden></button>
  <button class="hbtn" id="theme" aria-label="theme"></button></div>
 <p id="sub"></p></div></header>
<main class="wrap">
 <div class="search">
  <div class="bar">
   <div class="inbox"><input id="q" type="search" autocomplete="off" enterkeyhint="search"><button class="mic" id="mic" hidden aria-label="mic">🎤</button></div>
   <select id="lang" aria-label="ভাষা">
    <option value="bn">বাংলা</option>
    <option value="en">English</option>
    <option value="hi">हिंदी</option>
   </select>
   <button class="go" id="gobtn"></button>
  </div>
  <div class="chips" id="chips"></div>
 </div>
 <div class="net" id="net" hidden></div>
 <div class="tabs">
  <button class="tab on" id="t-search"></button>
  <button class="tab" id="t-browse"></button>
 </div>
 <div id="out"></div>
 <div id="browse" hidden></div>
 <footer><div class="credit">💡 Idea by <b>Kaushik Laskar</b></div><div id="foot"></div><div id="ready"></div></footer>
</main>
<script>
const DATA_V="__DATA_V__";
const T = {
 bn:{none:"কিছু পাওয়া যায়নি। অন্য শব্দ দিয়ে চেষ্টা করুন।",found:"টি ফল",shown:"দেখাচ্ছে",
  path:"🔌 তারের পথ",prot:"🛡️ সুরক্ষা (MCB / ফিউজ)",causes:"⚠️ সম্ভাব্য কারণ",checks:"🔍 কী চেক করবেন",remedy:"✅ সমাধান",details:"📄 বিস্তারিত",sheet:"শিট",
  sub:"MCB, তারের নম্বর বা ফল্ট লিখুন – অথবা 🎤 চেপে বলুন",search:"🔎 খোঁজা",browse:"📚 সব বিষয়",go:"খুঁজুন",ph:"যেমন: S1F160, 330417, AC চলছে না",
  chips:["S1F160","ব্যাটারি চার্জ হচ্ছে না","কোচ চালু হচ্ছে না","AC চলছে না","জল নেই","লাইট জ্বলছে না","পাওয়ার কার ইঞ্জিন স্টার্ট হচ্ছে না","হট কেস গরম হচ্ছে না"],
  copy:"🔗 লিংক কপি করুন",copied:"✓ কপি হয়েছে",foot:"ফল্ট খোঁজার তথ্য শুধু সাহায্যের জন্য। অফিসিয়াল ড্রয়িং ও ম্যানুয়াল মেনে চলুন।",
  offline:"📴 নেট নেই – ফোনে রাখা তথ্য থেকে দেখাচ্ছে।",nodata:"নেট নেই, আর তথ্য এখনও ফোনে রাখা হয়নি। একবার নেট থাকা অবস্থায় পাতাটা খুলুন।",
  ready:"✅ সব তথ্য ফোনে রাখা আছে – নেট ছাড়াও চলবে।",install:"📲 ফোনে বসান",listen:"🎤 বলুন…",micerr:"কথা বোঝা গেল না, আবার চেষ্টা করুন।",
  cats:{ht:"750V সাপ্লাই, ট্রান্সফর্মার ও SBC",bat:"ব্যাটারি, চার্জার ও 110V DC",ac:"AC (RMPU) ও কন্ট্রোল",light:"লাইট",l415:"415V লোড, সকেট ও এগজস্ট",water:"জল ও স্যানিটারি",pantry:"প্যান্ট্রি",pc:"পাওয়ার কার",other:"ডায়াগনোসিস, ব্রেক, PA ও অন্যান্য",info:"সাধারণ তথ্য ও রক্ষণাবেক্ষণ"}},
 en:{none:"Nothing found. Try other words.",found:"result(s)",shown:"showing",
  path:"🔌 Wiring path",prot:"🛡️ Protection (MCB / fuse)",causes:"⚠️ Possible causes",checks:"🔍 What to check",remedy:"✅ Remedy",details:"📄 Details",sheet:"Sheet",
  sub:"Type an MCB, wire number or fault – or tap 🎤 and speak",search:"🔎 Search",browse:"📚 All topics",go:"Search",ph:"e.g. S1F160, 330417, AC not working",
  chips:["S1F160","battery not charging","coach not ON","AC not working","no water","light not ON","power car engine not starting","hot case not heating"],
  copy:"🔗 Copy link",copied:"✓ Copied",foot:"For guidance only. Always follow the official drawing and manual.",
  offline:"📴 No internet – showing data saved on this phone.",nodata:"No internet, and the data is not saved on this phone yet. Open the page once while online.",
  ready:"✅ All data saved on this phone – works without internet.",install:"📲 Install",listen:"🎤 Listening…",micerr:"Could not hear that, please try again.",
  cats:{ht:"750V supply, transformer & SBC",bat:"Battery, charger & 110V DC",ac:"AC (RMPU) & control",light:"Lights",l415:"415V loads, sockets & exhaust",water:"Water & sanitary",pantry:"Pantry",pc:"Power car",other:"Diagnosis, brake, PA & others",info:"General info & maintenance"}},
 hi:{none:"कुछ नहीं मिला। दूसरे शब्दों से खोजें।",found:"परिणाम",shown:"दिखा रहे",
  path:"🔌 तार का रास्ता",prot:"🛡️ सुरक्षा (MCB / फ्यूज)",causes:"⚠️ संभावित कारण",checks:"🔍 क्या जांचें",remedy:"✅ समाधान",details:"📄 विवरण",sheet:"शीट",
  sub:"MCB, तार नंबर या फॉल्ट लिखें – या 🎤 दबाकर बोलें",search:"🔎 खोजें",browse:"📚 सभी विषय",go:"खोजें",ph:"उदा: S1F160, 330417, AC नहीं चल रहा",
  chips:["S1F160","बैटरी चार्ज नहीं हो रही","कोच चालू नहीं","AC नहीं चल रहा","पानी नहीं","लाइट नहीं जल रही","पावर कार इंजन स्टार्ट नहीं","हॉट केस गर्म नहीं"],
  copy:"🔗 लिंक कॉपी करें",copied:"✓ कॉपी हो गया",foot:"यह जानकारी केवल मार्गदर्शन के लिए है। आधिकारिक ड्रॉइंग और मैनुअल का पालन करें।",
  offline:"📴 इंटरनेट नहीं – फोन में रखी जानकारी से दिखा रहे हैं।",nodata:"इंटरनेट नहीं, और जानकारी अभी फोन में नहीं है। एक बार इंटरनेट रहते पेज खोलें।",
  ready:"✅ सारी जानकारी फोन में है – बिना इंटरनेट भी चलेगा।",install:"📲 फोन में जोड़ें",listen:"🎤 बोलिए…",micerr:"आवाज़ समझ नहीं आई, फिर से कोशिश करें।",
  cats:{ht:"750V सप्लाई, ट्रांसफॉर्मर और SBC",bat:"बैटरी, चार्जर और 110V DC",ac:"AC (RMPU) और कंट्रोल",light:"लाइट",l415:"415V लोड, सॉकेट और एग्ज़ॉस्ट",water:"पानी और सैनिटरी",pantry:"पैंट्री",pc:"पावर कार",other:"डायग्नोसिस, ब्रेक, PA और अन्य",info:"सामान्य जानकारी और रखरखाव"}}
};
const CAT_ORDER=["ht","bat","ac","light","l415","water","pantry","pc","other","info"];
const CAT_ICON={ht:"⚡",bat:"🔋",ac:"❄️",light:"💡",l415:"🔌",water:"💧",pantry:"🍲",pc:"🚂",other:"📟",info:"📘"};
const $=id=>document.getElementById(id);
let curTab="search", browseLoaded=null;
function esc(s){return String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]))}
function lang(){return $("lang").value}
function toast(m){const d=document.createElement("div");d.className="toast";d.textContent=m;document.body.appendChild(d);setTimeout(()=>d.remove(),2200)}

// ---------- ফোনে রাখা তথ্য দিয়ে খোঁজা (সার্ভারের /ask-এর একই নিয়ম) ----------
let DB=null, STOP=new Set(), SAME=[], STXT={}, TTXT={};
const isAscii=w=>/^[\x00-\x7f]*$/.test(w);
const reEsc=s=>s.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
function ent(l,id){return DB.langs[l][id]||DB.langs.en[id]}
function prep(d){
 DB=d; STOP=new Set(d.stop); SAME=d.same.map(g=>new Set(g));
 for(const id of d.ids){
  STXT[id]=["bn","en","hi"].map(l=>JSON.stringify(ent(l,id))).join(" ").toLowerCase();
  TTXT[id]=["bn","en","hi"].map(l=>ent(l,id).fault).join(" ").toLowerCase();
 }
}
function variants(w){for(const g of SAME) if(g.has(w)) return [...g]; return [w]}
function matches(w,text){return isAscii(w)?new RegExp("(^|[^a-z0-9])"+reEsc(w)+"(?![a-z0-9])").test(text):text.includes(w)}
const matchesAny=(w,text)=>variants(w).some(v=>matches(v,text));
const queryWords=q=>q.toLowerCase().split(/[\s,;?!।]+/).filter(Boolean);
function usefulWords(q){const w=queryWords(q),u=w.filter(x=>!STOP.has(x));return u.length?u:w}
function localAsk(q,l){
 const words=queryWords(q), useful=words.filter(x=>!STOP.has(x)), use=useful.length?useful:words, N=DB.ids.length;
 const hits={}, weight={};
 for(const w of use){ if(!hits[w]) hits[w]=new Set(DB.ids.filter(i=>matchesAny(w,STXT[i]))); weight[w]=Math.log((N+1)/(hits[w].size+1))+0.1 }
 const pairs=words.slice(1).map((y,k)=>[words[k],y]);
 let res=[];
 for(const i of DB.ids){
  let s=0;
  for(const w of use) if(hits[w].has(i)) s+=weight[w]*(matchesAny(w,TTXT[i])?3:1);
  if(s<=0) continue;
  for(const [x,y] of pairs) if(variants(x).some(a=>variants(y).some(b=>TTXT[i].includes(a+" "+b)))) s+=2*((weight[x]||0)+(weight[y]||0))+1;
  res.push([s,i]);
 }
 res.sort((a,b)=>b[0]-a[0]);
 if(res.length){const best=res[0][0];res=res.filter(r=>r[0]>=best*0.3)}
 const top=res.slice(0,5).map(r=>ent(l,r[1]));
 return top.length?{found:true,count:res.length,answers:top,warning:DB.warning[l]}:{found:false,message:DB.notfound[l],warning:DB.warning[l]};
}

// ---------- খোঁজা শব্দ হলুদ করে দেখানো ----------
function hl(text,words){
 text=String(text); const low=text.toLowerCase(); let r=[];
 for(const w of words){
  if(w.length<2) continue;
  if(isAscii(w)){const re=new RegExp("(^|[^a-z0-9])("+reEsc(w)+")(?![a-z0-9])","g");let m;while((m=re.exec(low))){const s=m.index+m[1].length;r.push([s,s+w.length]);re.lastIndex=s+w.length}}
  else{let p=0;while((p=low.indexOf(w,p))>=0){r.push([p,p+w.length]);p+=w.length}}
 }
 if(!r.length) return esc(text);
 r.sort((a,b)=>a[0]-b[0]); const m=[r[0]];
 for(const x of r.slice(1)){const last=m[m.length-1]; if(x[0]<=last[1]) last[1]=Math.max(last[1],x[1]); else m.push(x)}
 let out="",pos=0; for(const [a,b] of m){out+=esc(text.slice(pos,a))+"<mark>"+esc(text.slice(a,b))+"</mark>";pos=b}
 return out+esc(text.slice(pos));
}
function hlWords(q){const w=DB?usefulWords(q):queryWords(q);const all=new Set();for(const x of w)for(const v of (DB?variants(x):[x]))all.add(v);return [...all]}

function listHtml(arr,words){return "<ul>"+arr.map(x=>"<li>"+hl(x,words)+"</li>").join("")+"</ul>"}
function box(cls,title,arr,words){return arr&&arr.length?"<div class='box "+cls+"'><h3>"+title+"</h3>"+listHtml(arr,words)+"</div>":""}
function more(title,arr,words,open){
 if(!arr||!arr.length) return "";
 const body=listHtml(arr,words);
 // খোঁজা MCB / তারের নম্বর (অঙ্ক আছে এমন শব্দ) এই অংশে থাকলে নিজে থেকেই খুলে যাবে
 const codes=words.filter(w=>/[0-9]/.test(w)&&w.length>=2);
 const hasCode=codes.length&&listHtml(arr,codes).includes("<mark>");
 return "<details class='more'"+(open||hasCode?" open":"")+"><summary>"+title+"</summary>"+body+"</details>";
}
function card(a,t,words){
 const hasMain=(a.possible_causes&&a.possible_causes.length)||(a.checks&&a.checks.length);
 return "<div class='card'><h2>"+hl(a.system,words)+"</h2><div class='badges'><span class='badge id'>"+esc(a.id)+"</span>"
  +(a.sheet&&a.sheet!=="-"?"<span class='badge'>"+t.sheet+" "+esc(a.sheet)+"</span>":"")+(a.supply?"<span class='badge'>"+esc(a.supply)+"</span>":"")+"</div>"
  +box("cause",t.causes,a.possible_causes,words)+box("check",t.checks,a.checks,words)
  +(a.remedy?"<div class='remedy'><b>"+t.remedy+":</b> "+hl(a.remedy,words)+"</div>":"")
  +more(t.details,a.details,words,!hasMain)+more(t.path,a.path,words,false)+more(t.prot,a.protection,words,false)
  +"<div class='verify'>"+esc(a.verify||"")+"</div></div>";
}

function setLang(l){
 document.documentElement.lang=l; const t=T[l];
 $("q").placeholder=t.ph; $("sub").textContent=t.sub; $("gobtn").textContent=t.go;
 $("t-search").textContent=t.search; $("t-browse").textContent=t.browse; $("foot").textContent=t.foot;
 $("install").textContent=t.install;
 $("chips").innerHTML=t.chips.map(c=>"<button class='chip'>"+esc(c)+"</button>").join("");
 setReady(); setNet();
}
function quick(s){$("q").value=s;showTab("search");go()}
function showTab(tab){
 curTab=tab;
 $("t-search").classList.toggle("on",tab==="search"); $("t-browse").classList.toggle("on",tab==="browse");
 $("out").hidden=tab!=="search"; $("browse").hidden=tab!=="browse";
 if(tab==="browse") loadBrowse();
}
async function go(){
 const q=$("q").value.trim(), l=lang(), t=T[l];
 const url=new URL(location.href); if(q){url.searchParams.set("q",q);url.searchParams.set("lang",l)} else {url.searchParams.delete("q")}
 history.replaceState(null,"",url);
 if(!q){$("out").innerHTML="";return}
 showTab("search"); $("q").blur();
 let d;
 if(DB) d=localAsk(q,l);
 else{
  try{const r=await fetch("/ask?q="+encodeURIComponent(q)+"&lang="+l); d=await r.json()}
  catch(e){$("out").innerHTML="<div class='empty'>"+esc(t.nodata)+"</div>";return}
 }
 const words=hlWords(q);
 let h="";
 if(!d.found) h="<div class='empty'>"+esc(d.message||t.none)+"</div>";
 else{
  h+="<p class='count'>"+d.count+" "+t.found+" · "+t.shown+" "+d.answers.length+"</p>";
  for(const a of d.answers) h+=card(a,t,words);
 }
 h+="<div class='warn'>⚠️ "+esc(d.warning)+"</div>";
 h+="<p class='center'><button class='chip' id='copy'>"+t.copy+"</button></p>";
 $("out").innerHTML=h;
 window.scrollTo({top:document.querySelector(".tabs").offsetTop-8,behavior:"smooth"});
}
async function loadBrowse(){
 const l=lang(), t=T[l]; if(browseLoaded===(l+!!DB)) return;
 let items;
 if(DB) items=DB.ids.map(id=>({id,system:ent(l,id).system,cat:DB.cat[id]}));
 else{try{items=await (await fetch("/list?lang="+l)).json()}catch(e){$("browse").innerHTML="<div class='empty'>"+esc(t.nodata)+"</div>";return}}
 browseLoaded=l+!!DB;
 $("browse").innerHTML=CAT_ORDER.map(c=>{const list=items.filter(x=>(x.cat||"other")===c); if(!list.length) return "";
  return "<details class='cat'><summary><span class='ci'>"+CAT_ICON[c]+"</span><span>"+esc(t.cats[c])+"</span><span class='cn'>"+list.length+"</span></summary>"
   +list.map(x=>"<div class='sys' data-id='"+esc(x.id)+"'><span>"+esc(x.system)+"</span><b>"+esc(x.id)+"</b></div>").join("")+"</details>"}).join("");
}
function pick(id){$("q").value=id;showTab("search");go()}
function setReady(){$("ready").textContent=DB?T[lang()].ready:""}
function setNet(){$("net").hidden=navigator.onLine; $("net").textContent=T[lang()].offline}

// ---------- রাতের রং ----------
function setThemeBtn(){$("theme").textContent=document.documentElement.dataset.theme==="dark"?"☀️":"🌙"}
$("theme").onclick=()=>{const n=document.documentElement.dataset.theme==="dark"?"light":"dark";document.documentElement.dataset.theme=n;localStorage.setItem("theme",n);setThemeBtn()};

// ---------- মুখে বলে খোঁজা ----------
const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
if(SR){
 $("mic").hidden=false;
 $("mic").onclick=()=>{
  const r=new SR(); r.lang={bn:"bn-IN",hi:"hi-IN",en:"en-IN"}[lang()]; r.interimResults=false; r.maxAlternatives=1;
  $("mic").classList.add("rec"); $("q").value=""; $("q").placeholder=T[lang()].listen;
  r.onresult=e=>{$("q").value=e.results[0][0].transcript;go()};
  r.onerror=()=>toast(T[lang()].micerr);
  r.onend=()=>{$("mic").classList.remove("rec");$("q").placeholder=T[lang()].ph};
  try{r.start()}catch(e){$("mic").classList.remove("rec")}
 };
}

// ---------- ফোনে অ্যাপের মতো বসানো ----------
let installEvt=null;
addEventListener("beforeinstallprompt",e=>{e.preventDefault();installEvt=e;$("install").hidden=false});
$("install").onclick=async()=>{if(!installEvt)return;installEvt.prompt();await installEvt.userChoice;installEvt=null;$("install").hidden=true};
if("serviceWorker" in navigator) addEventListener("load",()=>navigator.serviceWorker.register("/sw.js").catch(()=>{}));
addEventListener("online",setNet); addEventListener("offline",setNet);

// ---------- বোতাম ও তালিকার ক্লিক ----------
$("gobtn").onclick=go;
$("t-search").onclick=()=>showTab("search");
$("t-browse").onclick=()=>showTab("browse");
$("chips").onclick=e=>{const b=e.target.closest(".chip");if(b)quick(b.textContent)};
$("browse").onclick=e=>{const s=e.target.closest(".sys");if(s)pick(s.dataset.id)};
$("out").onclick=e=>{if(e.target.id==="copy")navigator.clipboard.writeText(location.href).then(()=>{e.target.textContent=T[lang()].copied;setTimeout(()=>{e.target.textContent=T[lang()].copy},1500)})};
$("q").addEventListener("keydown",e=>{if(e.key==="Enter")go()});
$("lang").addEventListener("change",()=>{localStorage.setItem("lang",lang());setLang(lang());if($("q").value.trim())go();else if(curTab==="browse")loadBrowse()});

// ---------- শুরু ----------
(function init(){
 const p=new URLSearchParams(location.search), l=p.get("lang")||localStorage.getItem("lang");
 if(l&&T[l]) $("lang").value=l;
 setThemeBtn(); setLang(lang());
 if(p.get("q")){$("q").value=p.get("q");go()}
 fetch("/data?v="+DATA_V).then(r=>r.json()).then(d=>{prep(d);setReady();if(curTab==="browse"){browseLoaded=null;loadBrowse()}}).catch(()=>{});
})();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE.replace("__DATA_V__", DATA_V)


# `python main.py` চালালে সার্ভার চালু হবে (http://127.0.0.1:8000)
# Render-এর মতো হোস্টিং PORT environment variable দিয়ে পোর্ট ঠিক করে দেয়
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
