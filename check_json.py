"""তিনটে ফাইল (faults_en / faults_bn / faults_hi) ঠিক আছে কিনা পরীক্ষা করে।

চালান:  python check_json.py
নতুন fault যোগ করার পরে আর GitHub-এ পাঠানোর আগে চালিয়ে নিন।
"""
import json
import sys

LANGS = ["en", "bn", "hi"]
REQUIRED = ["id", "fault", "system", "verify"]
LISTS = ["details", "path", "protection", "possible_causes", "checks"]

problems = []
data = {}
for lang in LANGS:
    name = f"faults_{lang}.json"
    try:
        with open(name, encoding="utf-8") as f:
            data[lang] = json.load(f)
    except json.JSONDecodeError as e:
        sys.exit(f"[ভুল] {name}: JSON ঠিক নেই – লাইন {e.lineno}, কলাম {e.colno}: {e.msg}")
    ids = [x.get("id") for x in data[lang]]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        problems.append(f"{name}: একই id দুবার আছে: {dup}")
    for x in data[lang]:
        for k in REQUIRED:
            if not x.get(k):
                problems.append(f"{name}: {x.get('id')} – '{k}' ফাঁকা বা নেই")
        for k in LISTS:
            if k in x and not isinstance(x[k], list):
                problems.append(f"{name}: {x.get('id')} – '{k}' লিস্ট [ ] হতে হবে")

en_ids = [x["id"] for x in data["en"]]
for lang in ("bn", "hi"):
    other = [x["id"] for x in data[lang]]
    missing = [i for i in en_ids if i not in other]
    extra = [i for i in other if i not in en_ids]
    if missing:
        print(f"[সতর্কতা] faults_{lang}.json-এ অনুবাদ নেই (ইংরেজি দেখাবে): {missing}")
    if extra:
        problems.append(f"faults_{lang}.json-এ এমন id আছে যা faults_en.json-এ নেই: {extra}")

print("এন্ট্রি সংখ্যা:", {lang: len(data[lang]) for lang in LANGS})
if problems:
    print("\n".join("[ভুল] " + p for p in problems))
    sys.exit(1)
print("সব ঠিক আছে ✔")
