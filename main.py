import json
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


@app.get("/ask")
def ask(q: str, lang: str = "bn"):
    if lang not in LANGS:
        lang = "bn"
    words = [w for w in q.lower().split() if w]
    results = []
    for i in ids:
        if not any(w in search_text[i] for w in words):
            continue
        score = sum(3 if w in title_text[i] else 1 for w in words if w in search_text[i])
        results.append((score, i))
    results.sort(key=lambda r: r[0], reverse=True)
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
<html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>LHB SBC S1 Fault Finder</title>
<style>
 body{font-family:system-ui,sans-serif;max-width:900px;margin:20px auto;padding:0 12px;background:#f5f7fa;color:#222}
 h1{font-size:22px}
 .bar{display:flex;gap:8px;flex-wrap:wrap}
 input{flex:1;min-width:200px;padding:10px;font-size:16px;border:1px solid #bbb;border-radius:8px}
 select,button{padding:10px;font-size:16px;border-radius:8px;border:1px solid #bbb}
 button{background:#1565c0;color:#fff;border:none;cursor:pointer}
 .card{background:#fff;border-radius:10px;padding:14px;margin:14px 0;box-shadow:0 1px 3px rgba(0,0,0,.12)}
 .card h2{font-size:18px;margin:0 0 4px;color:#1565c0}
 .meta{font-size:13px;color:#666;margin-bottom:8px}
 h3{font-size:15px;margin:10px 0 4px}
 li{margin:3px 0}
 .warn{background:#fff3e0;border-left:4px solid #ef6c00;padding:8px;border-radius:6px;font-size:14px}
 .verify{font-size:12px;color:#888}
</style></head><body>
<h1>⚡ LHB SBC S1 Fault Finder</h1>
<div class="bar">
 <input id="q" placeholder="MCB / wire no. / fault (e.g. S1F160, 330417, battery)">
 <select id="lang">
  <option value="bn">বাংলা</option>
  <option value="en">English</option>
  <option value="hi">हिंदी</option>
 </select>
 <button onclick="go()">🔍</button>
</div>
<div id="out"></div>
<script>
const L = {
 bn:{path:"তারের পথ",prot:"সুরক্ষা",causes:"সম্ভাব্য কারণ",checks:"কী চেক করবেন",remedy:"সমাধান",details:"বিস্তারিত",sheet:"শিট"},
 en:{path:"Wiring path",prot:"Protection",causes:"Possible causes",checks:"Checks",remedy:"Remedy",details:"Details",sheet:"Sheet"},
 hi:{path:"तार का रास्ता",prot:"सुरक्षा",causes:"संभावित कारण",checks:"क्या जांचें",remedy:"समाधान",details:"विवरण",sheet:"शीट"}
};
function esc(s){return String(s).replace(/[&<>]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;"}[c]))}
function list(t,a){return a&&a.length?"<h3>"+t+"</h3><ul>"+a.map(x=>"<li>"+esc(x)+"</li>").join("")+"</ul>":""}
async function go(){
 const q=document.getElementById("q").value.trim(), lang=document.getElementById("lang").value, t=L[lang];
 if(!q) return;
 const r=await fetch("/ask?q="+encodeURIComponent(q)+"&lang="+lang), d=await r.json();
 let h="<p class='warn'>⚠️ "+esc(d.warning)+"</p>";
 if(!d.found){h+="<p>"+esc(d.message)+"</p>"}
 else for(const a of d.answers){
  h+="<div class='card'><h2>"+esc(a.system)+"</h2><div class='meta'>"+(a.sheet?t.sheet+" "+esc(a.sheet)+" · ":"")+esc(a.id)+(a.supply?" · "+esc(a.supply):"")+"</div>"
   +list(t.details,a.details)+list(t.path,a.path)+list(t.prot,a.protection)+list(t.causes,a.possible_causes)+list(t.checks,a.checks)
   +(a.remedy?"<h3>"+t.remedy+"</h3><p>"+esc(a.remedy)+"</p>":"")+"<p class='verify'>"+esc(a.verify||"")+"</p></div>";
 }
 document.getElementById("out").innerHTML=h;
}
document.getElementById("q").addEventListener("keydown",e=>{if(e.key==="Enter")go()});
document.getElementById("lang").addEventListener("change",()=>{if(document.getElementById("q").value.trim())go()});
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
