"""অ্যাপ বানানোর আগে চালাতে হয়: সাইটের পাতা, সব তথ্য আর আইকন অ্যাপের ভেতরে কপি করে।

    python android/make_assets.py

main.py থেকেই পাতা আর তথ্য নেয়, তাই সাইটে যা বদলায় অ্যাপেও তাই আসে।
অ্যাপে যেটা কাজ করে না (service worker, ব্রাউজারের mic) সেটা বদলে অ্যাপের নিজের ব্যবস্থা বসায়।
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SITE = "https://lhb-fault-api.onrender.com/"

sys.path.insert(0, ROOT)
os.chdir(ROOT)
import main  # noqa: E402

ASSETS = os.path.join(HERE, "app", "src", "main", "assets")
RES = os.path.join(HERE, "app", "src", "main", "res")


def swap(text, old, new):
    # পাতায় ঠিক একবার না পেলে বিল্ড থামিয়ে দেয়, যাতে ভুল অ্যাপ না বেরোয়
    n = text.count(old)
    if n != 1:
        sys.exit(f"make_assets: expected 1 match, found {n}: {old[:60]!r}")
    return text.replace(old, new)


# অ্যাপের ভেতরে mic আর লিংক কপি অ্যাপের নিজের রাস্তায় চলে
APP_HEAD = r"""<style>#net,#install{display:none!important}</style>
<script>
(function(){
 if(!window.AppBridge) return;
 window.__appSpeech=function(text,err){var r=window.__appSR;window.__appSR=null;if(!r)return;
  if(text){if(r.onresult)r.onresult({results:[[{transcript:text}]]})}
  else if(err!=="cancel"){if(r.onerror)r.onerror({error:err||"none"})}
  if(r.onend)r.onend()};
 try{ if(AppBridge.canListen()){
  window.SpeechRecognition=function(){this.lang="bn-IN"};
  window.SpeechRecognition.prototype.start=function(){window.__appSR=this;AppBridge.listen(this.lang)};
 } }catch(e){}
})();
</script>
"""

html = main.PAGE.replace("__DATA_V__", main.DATA_V)
html = swap(html, '<meta name="apple-mobile-web-app-capable" content="yes">',
            '<meta name="apple-mobile-web-app-capable" content="yes">\n' + APP_HEAD)
html = swap(html, 'if("serviceWorker" in navigator) addEventListener("load",()=>navigator.serviceWorker.register("/sw.js").catch(()=>{}));',
            "// অ্যাপে service worker লাগে না: সব তথ্য অ্যাপের ভেতরেই আছে")
html = swap(html, "navigator.clipboard.writeText(location.href)",
            'Promise.resolve(AppBridge.copyText("' + SITE + '"+location.search))')

os.makedirs(ASSETS, exist_ok=True)
with open(os.path.join(ASSETS, "index.html"), "w", encoding="utf-8") as f:
    f.write(html)
with open(os.path.join(ASSETS, "data.json"), "w", encoding="utf-8") as f:
    f.write(main._payload)
with open(os.path.join(ASSETS, "manifest.webmanifest"), "w", encoding="utf-8") as f:
    json.dump(main.MANIFEST, f, ensure_ascii=False)
for png in ("icon-192.png", "icon-512.png", "apple-touch-icon.png"):
    shutil.copy(os.path.join(ROOT, png), os.path.join(ASSETS, png))

# অ্যাপের আইকন (ফোনের হোম স্ক্রিনে যেটা দেখা যায়)
mip = os.path.join(RES, "mipmap-xxxhdpi")
os.makedirs(mip, exist_ok=True)
shutil.copy(os.path.join(ROOT, "icon-192.png"), os.path.join(mip, "ic_launcher.png"))

print(f"assets ready: {len(main.ids)} entries, data v{main.DATA_V}")
