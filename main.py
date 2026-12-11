import json
import math
import re
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI(title="LHB SBC S1 Electrical Fault API")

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


@app.get("/list")
def list_all(lang: str = "bn"):
    if lang not in LANGS:
        lang = "bn"
    return [{"id": i, "sheet": entry(lang, i).get("sheet"), "system": entry(lang, i)["system"]} for i in ids]


# ---------- ব্রাউজারে খোঁজার পাতা (ভাষা বেছে নেওয়ার ড্রপডাউন সহ) ----------
PAGE = """<!DOCTYPE html>
<html lang="bn"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LHB SBC S1 Fault Finder</title>
<style>
 :root{--blue:#1565c0;--blue2:#0d47a1;--bg:#f3f6fb;--card:#fff;--ink:#1d2430;--mute:#6b7585;--line:#e3e8f0;--warn:#fff4e5;--warnb:#ef6c00}
 *{box-sizing:border-box}
 body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--bg);color:var(--ink)}
 header{background:linear-gradient(135deg,var(--blue),var(--blue2));color:#fff;padding:22px 16px 56px}
 .wrap{max-width:920px;margin:0 auto;padding:0 14px}
 header h1{margin:0;font-size:22px;font-weight:700}
 header p{margin:6px 0 0;opacity:.85;font-size:14px}
 .search{margin-top:-38px;background:var(--card);border-radius:14px;padding:14px;box-shadow:0 6px 20px rgba(13,71,161,.15)}
 .bar{display:flex;gap:8px;flex-wrap:wrap}
 .bar input{flex:1;min-width:180px;padding:12px 14px;font-size:16px;border:1px solid var(--line);border-radius:10px;outline:none}
 .bar input:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(21,101,192,.15)}
 select,.btn{padding:12px 14px;font-size:15px;border-radius:10px;border:1px solid var(--line);background:#fff;color:var(--ink)}
 .btn-primary{background:var(--blue);color:#fff;border:none;cursor:pointer;font-weight:600}
 .btn-primary:hover{background:var(--blue2)}
 .chips{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}
 .chip{font-size:13px;padding:6px 10px;border-radius:999px;background:#e8f0fe;color:var(--blue);border:none;cursor:pointer}
 .tabs{display:flex;gap:6px;margin:16px 0 4px}
 .tab{flex:1;padding:10px;border-radius:10px;border:1px solid var(--line);background:#fff;cursor:pointer;font-size:15px}
 .tab.on{background:var(--ink);color:#fff;border-color:var(--ink)}
 .count{font-size:13px;color:var(--mute);margin:12px 2px 0}
 .card{background:var(--card);border-radius:14px;padding:16px;margin:12px 0;box-shadow:0 1px 3px rgba(0,0,0,.08);border-left:5px solid var(--blue)}
 .card h2{font-size:17px;margin:0 0 6px;line-height:1.35}
 .badges{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px}
 .badge{font-size:12px;padding:3px 9px;border-radius:999px;background:#eef2f7;color:#37435a}
 .badge.id{background:#e8f0fe;color:var(--blue);font-weight:600}
 details{border-top:1px solid var(--line);padding:10px 0}
 summary{cursor:pointer;font-weight:600;font-size:15px;list-style:none}
 summary::-webkit-details-marker{display:none}
 summary:before{content:"▸ ";color:var(--blue)}
 details[open] summary:before{content:"▾ "}
 details ul{margin:8px 0 0;padding-left:20px}
 li{margin:5px 0;line-height:1.5;font-size:15px}
 .remedy{background:#e8f5e9;border-radius:10px;padding:10px 12px;font-size:15px;margin-top:10px}
 .verify{font-size:12px;color:var(--mute);margin-top:10px}
 .warn{background:var(--warn);border-left:4px solid var(--warnb);padding:10px 12px;border-radius:10px;font-size:14px;margin-top:14px}
 .empty{text-align:center;color:var(--mute);padding:40px 10px}
 .sys{background:#fff;border-radius:12px;padding:12px 14px;margin:8px 0;display:flex;justify-content:space-between;gap:10px;align-items:center;cursor:pointer;border:1px solid var(--line)}
 .sys:hover{border-color:var(--blue)}
 .sys b{font-size:14px;color:var(--blue);white-space:nowrap}
 .sys span{font-size:15px}
 footer{text-align:center;font-size:12px;color:var(--mute);padding:24px 0}
 @media (max-width:520px){header h1{font-size:19px}.bar input{flex:1 1 100%}.bar select{flex:1 1 55%}.bar .btn-primary{flex:1 1 35%}}
</style></head><body>
<header><div class="wrap"><h1>⚡ LHB SBC S1 Fault Finder</h1>
<p id="sub">MCB, তারের নম্বর বা ফল্ট লিখে খুঁজুন</p></div></header>
<main class="wrap">
 <div class="search">
  <div class="bar">
   <input id="q" type="search" autocomplete="off" placeholder="যেমন: S1F160, 330417, ব্যাটারি চার্জ">
   <select id="lang" aria-label="ভাষা">
    <option value="bn">বাংলা</option>
    <option value="en">English</option>
    <option value="hi">हिंदी</option>
   </select>
   <button class="btn-primary" onclick="go()">খুঁজুন</button>
  </div>
  <div class="chips" id="chips"></div>
 </div>
 <div class="tabs">
  <button class="tab on" id="t-search" onclick="showTab('search')">খোঁজা</button>
  <button class="tab" id="t-browse" onclick="showTab('browse')">সব বিষয়</button>
 </div>
 <div id="out"></div>
 <div id="browse" hidden></div>
 <footer id="foot"></footer>
</main>
<script>
const T = {
 bn:{title:"খোঁজার ফল",none:"কিছু পাওয়া যায়নি। অন্য শব্দ দিয়ে চেষ্টা করুন।",found:"টি ফল পাওয়া গেছে",shown:"প্রথম",
  path:"তারের পথ",prot:"সুরক্ষা",causes:"সম্ভাব্য কারণ",checks:"কী চেক করবেন",remedy:"সমাধান",details:"বিস্তারিত",sheet:"শিট",
  sub:"MCB, তারের নম্বর বা ফল্ট লিখে খুঁজুন",search:"খোঁজা",browse:"সব বিষয়",search_btn:"খুঁজুন",
  chips:["S1F160","ব্যাটারি চার্জ হচ্ছে না","কোচ চালু হচ্ছে না","AC চলছে না","জল নেই","লাইট জ্বলছে না","পাওয়ার কার ইঞ্জিন স্টার্ট হচ্ছে না","হট কেস গরম হচ্ছে না"],
  copy:"লিংক কপি করুন",copied:"কপি হয়েছে",foot:"ফল্ট খোঁজার তথ্য শুধু সাহায্যের জন্য। অফিসিয়াল ড্রয়িং ও ম্যানুয়াল মেনে চলুন।"},
 en:{title:"Results",none:"Nothing found. Try other words.",found:"result(s) found",shown:"first",
  path:"Wiring path",prot:"Protection",causes:"Possible causes",checks:"Checks",remedy:"Remedy",details:"Details",sheet:"Sheet",
  sub:"Search by MCB, wire number or fault",search:"Search",browse:"All systems",search_btn:"Search",
  chips:["S1F160","battery not charging","coach not ON","AC not working","no water","light not ON","power car engine not starting","hot case not heating"],
  copy:"Copy link",copied:"Copied",foot:"For guidance only. Always follow the official drawing and manual."},
 hi:{title:"खोज परिणाम",none:"कुछ नहीं मिला। दूसरे शब्दों से खोजें।",found:"परिणाम मिले",shown:"पहले",
  path:"तार का रास्ता",prot:"सुरक्षा",causes:"संभावित कारण",checks:"क्या जांचें",remedy:"समाधान",details:"विवरण",sheet:"शीट",
  sub:"MCB, तार नंबर या फॉल्ट से खोजें",search:"खोजें",browse:"सभी विषय",search_btn:"खोजें",
  chips:["S1F160","बैटरी चार्ज नहीं हो रही","कोच चालू नहीं","AC नहीं चल रहा","पानी नहीं","लाइट नहीं जल रही","पावर कार इंजन स्टार्ट नहीं","हॉट केस गर्म नहीं"],
  copy:"लिंक कॉपी करें",copied:"कॉपी हो गया",foot:"यह जानकारी केवल मार्गदर्शन के लिए है। आधिकारिक ड्रॉइंग और मैनुअल का पालन करें।"}
};
let curTab="search";
function esc(s){return String(s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
function lang(){return document.getElementById("lang").value}
function section(title,arr){return arr&&arr.length?"<details open><summary>"+esc(title)+"</summary><ul>"+arr.map(x=>"<li>"+esc(x)+"</li>").join("")+"</ul></details>":""}
function setLang(l){
 document.documentElement.lang=l; const t=T[l];
 document.getElementById("q").placeholder=t.chips[0]==="S1F160"?(l==="bn"?"যেমন: S1F160, 330417, ব্যাটারি চার্জ":l==="en"?"e.g. S1F160, 330417, battery":"उदा: S1F160, 330417, बैटरी"):"";
 document.getElementById("sub").textContent=t.sub;
 document.getElementById("t-search").textContent=t.search;
 document.getElementById("t-browse").textContent=t.browse;
 document.querySelector(".btn-primary").textContent=t.search_btn;
 document.getElementById("foot").textContent=t.foot;
 document.getElementById("chips").innerHTML=t.chips.map(c=>"<button class='chip' onclick='quick(this.textContent)'>"+esc(c)+"</button>").join("");
}
function quick(s){document.getElementById("q").value=s;showTab("search");go()}
function showTab(tab){
 curTab=tab;
 document.getElementById("t-search").classList.toggle("on",tab==="search");
 document.getElementById("t-browse").classList.toggle("on",tab==="browse");
 document.getElementById("out").hidden=tab!=="search";
 document.getElementById("chips").hidden=tab!=="search";
 document.getElementById("browse").hidden=tab!=="browse";
 if(tab==="browse") loadBrowse();
}
async function go(){
 const q=document.getElementById("q").value.trim(), l=lang(), t=T[l];
 const url=new URL(location.href); if(q){url.searchParams.set("q",q);url.searchParams.set("lang",l)} else {url.searchParams.delete("q")}
 history.replaceState(null,"",url);
 if(!q){document.getElementById("out").innerHTML="";return}
 showTab("search");
 const r=await fetch("/ask?q="+encodeURIComponent(q)+"&lang="+l), d=await r.json();
 let h="";
 if(!d.found){h="<div class='empty'>"+esc(d.message||t.none)+"</div>"}
 else{
  h+="<p class='count'>"+d.count+" "+t.found+" · "+t.shown+" "+d.answers.length+"</p>";
  for(const a of d.answers){
   h+="<div class='card'><h2>"+esc(a.system)+"</h2><div class='badges'><span class='badge id'>"+esc(a.id)+"</span>"
    +(a.sheet?"<span class='badge'>"+t.sheet+" "+esc(a.sheet)+"</span>":"")+(a.supply?"<span class='badge'>"+esc(a.supply)+"</span>":"")+"</div>"
    +section(t.details,a.details)+section(t.path,a.path)+section(t.prot,a.protection)+section(t.causes,a.possible_causes)+section(t.checks,a.checks)
    +(a.remedy?"<div class='remedy'><b>"+t.remedy+":</b> "+esc(a.remedy)+"</div>":"")
    +"<div class='verify'>"+esc(a.verify||"")+"</div></div>";
  }
 }
 h+="<div class='warn'>⚠️ "+esc(d.warning)+"</div>";
 h+="<p style='text-align:center'><button class='chip' onclick='copyLink()'>🔗 "+t.copy+"</button></p>";
 document.getElementById("out").innerHTML=h;
 window.scrollTo({top:document.querySelector(".tabs").offsetTop-8,behavior:"smooth"});
}
function copyLink(){
 navigator.clipboard.writeText(location.href).then(()=>{const b=event.target;b.textContent="✓ "+T[lang()].copied;setTimeout(()=>{b.textContent="🔗 "+T[lang()].copy},1500)});
}
let browseLoaded=null;
async function loadBrowse(){
 const l=lang(); if(browseLoaded===l) return; browseLoaded=l;
 const r=await fetch("/list?lang="+l), items=await r.json();
 document.getElementById("browse").innerHTML=items.map(x=>"<div class='sys' onclick=\\"pick('"+esc(x.id)+"')\\"><span>"+esc(x.system)+"</span><b>"+esc(x.id)+"</b></div>").join("");
}
function pick(id){document.getElementById("q").value=id;showTab("search");go()}
document.getElementById("q").addEventListener("keydown",e=>{if(e.key==="Enter")go()});
document.getElementById("lang").addEventListener("change",()=>{setLang(lang());browseLoaded=null;if(document.getElementById("q").value.trim())go();else if(curTab==="browse")loadBrowse()});
// শুরুতে: লিংকে q/lang থাকলে সেটাই খুঁজবে
(function init(){
 const p=new URLSearchParams(location.search), l=p.get("lang");
 if(l&&T[l]) document.getElementById("lang").value=l;
 setLang(lang());
 if(p.get("q")){document.getElementById("q").value=p.get("q");go()}
})();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE


# `python main.py` চালালে সার্ভার চালু হবে (http://127.0.0.1:8000)
# Render-এর মতো হোস্টিং PORT environment variable দিয়ে পোর্ট ঠিক করে দেয়
if __name__ == "__main__":
    import os
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
