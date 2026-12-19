<div dir="rtl">

# تنبيه البطارية

**برنامج صغير جنب الساعة بينبّهك توصّل الشاحن لما البطارية تقلّ، وتفصله لما تتملي، عشان تعيش أطول.**

> **للكمبيوتر بس — لابتوب ويندوز 10 و 11.**

## بيعمل إيه

- **بيقعد جنب الساعة** وأيقونته بتتغيّر بلون البطارية، وبيبص عليها كل فترة (الافتراضي كل 60 ثانية).
- **تنبيه بصوت ونافذة** لما البطارية تنزل تحت **20%** («وصّل الشاحن») أو تطلع فوق **80%** («افصل الشاحن»).
  والحدّين دول بتغيّرهم من الإعدادات.
- **الوقت الباقي** في البطارية، وهل الشاحن متوصّل ولا لأ.
- **سجل استهلاك البطارية** برسم بياني (آخر 500 قراية).
- اختياري: **يشغّل «موفّر الطاقة» بتاع ويندوز** لما البطارية تقلّ.
- **يشتغل مع الويندوز** (من الإعدادات)، وبيتفتح مرة واحدة بس.
- **عربي وإنجليزي**، و**وضع فاتح وغامق**. والإعدادات بتتحفظ جنب البرنامج.

## التشغيل

حمّل `Battery Alert.exe` من [صفحة التحميل](https://github.com/ahmedsalah-analyst/battery-alert/releases/latest):
ملف واحد، مش محتاج تثبيت.

</div>

```bash
pip install -r requirements.txt
python main.py                    # من الكود
build.bat                         # يعمل dist\Battery Alert.exe (PyInstaller)
```

<div dir="rtl">

**الواجهة** HTML و CSS و JavaScript جوه نافذة [pywebview](https://pywebview.flowrl.com/)، والأيقونة اللي جنب الساعة
بـ pystray، وقراية البطارية بـ psutil.

**الترخيص:** MIT.

</div>

---

**English:** a small Windows tray app (**Windows 10/11 laptops only**) that tells you to plug in the charger when the battery drops below 20% and to unplug it above 80% (both adjustable), with a sound and a popup. It shows the time left and charging state, keeps a battery history chart (last 500 readings), can switch on Windows Battery Saver when low, can start with Windows (single instance), and has Arabic/English and light/dark themes. The UI is HTML/CSS/JS in a pywebview window; the tray icon uses pystray and the battery readings use psutil.
