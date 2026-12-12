# LHB Fault Finder – Android অ্যাপ

সাইটের (https://lhb-fault-api.onrender.com/) পাতা আর সব তথ্য অ্যাপের ভেতরেই রাখা, তাই নেট ছাড়াই চলে।
বাংলা, English, हिंदी, রাতের রং, মুখে বলে খোঁজা (ফোনের Google কথা-বোঝা দিয়ে) সব আছে।

## অ্যাপ নামানো
সবসময় সবচেয়ে নতুন APK:
https://github.com/laskar784/LHB-FAULT-API/releases/latest/download/LHB-Fault-Finder.apk

ফোনে খুলে Install চাপুন। প্রথমবার ফোন "অজানা উৎস থেকে বসানোর" অনুমতি চাইবে, Settings-এ গিয়ে চালু করুন।

## কীভাবে বানানো হয়
- `faults_*.json` বা `main.py` বদলে main-এ তুললে GitHub Actions (`.github/workflows/android-apk.yml`) নিজে থেকে নতুন APK বানিয়ে Releases-এ রাখে।
- `make_assets.py` main.py থেকে পাতা আর তথ্য নিয়ে অ্যাপের `assets` ফোল্ডারে রাখে।
- অ্যাপের কোড: `app/src/main/java/com/laskar784/lhbfault/MainActivity.java` (একটা WebView, যেটা assets থেকে পাতা খোলে)।
- সই করার চাবি রিপোতে রাখা হয় না। GitHub secret `KEYSTORE_B64` (PKCS12 ফাইল, base64) আর `KEYSTORE_PASSWORD` থাকলে সেটা দিয়ে সই হয়; না থাকলে GitHub-এ রেখে দেওয়া debug চাবি দিয়ে। চাবি বদলে গেলে নতুন APK বসাতে আগে পুরনো অ্যাপটা মুছতে হয়।

নিজের কম্পিউটারে বানাতে চাইলে: `python android/make_assets.py`, তারপর `android` ফোল্ডারটা Android Studio-তে খুলে Run।
