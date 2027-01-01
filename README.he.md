<div dir="rtl">

<p align="center"><img src="docs/banner.he.jpg" alt="טיפה: תחזית גשם לשעה הקרובה, לפי מכ&quot;ם" width="100%"></p>

<p align="center">
  <a href="https://github.com/rotemmalky/tipa-engine/actions/workflows/collect.yml"><img src="https://github.com/rotemmalky/tipa-engine/actions/workflows/collect.yml/badge.svg?branch=main" alt="מצב האיסוף"></a>
  <a href="https://github.com/rotemmalky/tipa-engine/actions/workflows/tests.yml"><img src="https://github.com/rotemmalky/tipa-engine/actions/workflows/tests.yml/badge.svg?branch=main" alt="מצב הבדיקות"></a>
  <img src="https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white" alt="Python 3.12">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2dd4bf" alt="רישיון MIT"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>עברית</b></p>

# טיפה

**טיפה** היא אפליקציית Android שמטרתה להתריע לפני שמתחיל לרדת גשם במקום שבו אתה נמצא. כאן נמצאים מנוע התחזית, שמחשב תחזית לשעה הקרובה מתמונות המכ"ם של השירות המטאורולוגי הישראלי, וארכיון של התמונות לבדיקת המנוע.

האפליקציה מחשבת את התחזית בטלפון, ישירות מהתמונות הציבוריות, ולכן אין שרת לתחזק ואין מקורות נתונים בתשלום.

## מצב הפרויקט

| הרכיב | מה הוא עושה | מצב |
|---|---|---|
| **ארכיון המכ"ם** | שומר כל תמונת מכ"ם שמתפרסמת | פעיל |
| **מנוע התחזית** | סיכוי ועוצמה לכל נקודה, עד 60 דקות קדימה | גרסה ראשונה: הזזה של המכ"ם. תיקון העוצמה זמני, והסיכויים עוד לא מכוילים |
| **אפליקציית Android** | מסך ראשי, מפה והתראות | בפיתוח |

> **דיוק:** הדיוק של התחזית עוד לא נמדד על מספיק ימי גשם. תוצאות יתפרסמו כאן רק אחרי שיימדדו מול מה שירד בפועל.

## איך זה עובד

```mermaid
flowchart LR
    IMS["השירות המטאורולוגי<br/>רשימת תמונות ציבורית"] --> C["איסוף<br/>הרצות קצרות מתוזמנות"]
    C --> V{"התמונה<br/>שלמה?"}
    V -- כן --> R[("ארכיון<br/>Release לכל יום")]
    V -- לא --> N["ניסיון נוסף<br/>בהרצה הבאה"]
    R --> T["בדיקות דיוק"]
    IMS -.-> A["אפליקציית Android, בפיתוח<br/>המנוע רץ בטלפון"]
    T -.-> A
```

השירות המטאורולוגי מציג רק את השעתיים האחרונות, ולכן תמונה שלא נשמרה בזמן אבודה. האיסוף בנוי סביב זה:

- **השלמה עצמית.** כל הרצה שומרת את כל מה שחסר מהרשימה, ולא רק את התמונה האחרונה. מה שהרצה אחת פספסה נשמר בזו שאחריה.
- **בדיקת שלמות.** כל קובץ נבדק עד הסוף לפני השמירה. קובץ קטוע או פגום לא נכנס לארכיון.
- **זיהוי תקלות.** אם שעה שלמה אין תמונה חדשה, נפתח Issue אחד, והוא נסגר לבד כשהאיסוף חוזר. גם חשד לחור בארכיון נרשם כ-Issue.

## התחזית

המנוע מודד איך הגשם זז בארבע התמונות האחרונות, מזיז את התמונה האחרונה לפי התנועה הזאת, ונותן לכל נקודה סיכוי ועוצמה לכל אחד מ-12 הצעדים הבאים של 5 דקות. אם חסרות תמונות הוא משתמש במה שיש, ועם תמונה אחת בלבד הוא מציג רק את המדידה.

כשהמכ"ם הרגיל לא זמין, האפליקציה יכולה להציג במקומו את הגשם האחרון שנמדד במכ"ם המשולב, בלי תחזית ובלי התראות.

המנוע כתוב פעמיים: ב-Python לניסויים, וב-Kotlin לטלפון. בדיקה אוטומטית מוודאת ששתי הגרסאות נותנות אותה תחזית.

הפקודה `python -m engine.run --out out` כותבת תחזית אחת לקבצים. קוראים קודם את `latest.json`, והוא נותן את שמות שני האחרים. ב-Release בשם [`live`](../../releases/tag/live) יש דוגמה שמתעדכנת רק ידנית, ולכן אין להסתמך עליה למזג האוויר הנוכחי.

| הקובץ | תוכן אחרי פתיחת ה-gzip, בית אחד לכל ערך |
|---|---|
| `forecast-*.bin.gz` | לפי הסדר: שכבה, זמן, שורה, עמודה. גודל 2×13×288×288. שכבה 0 היא סיכוי (0 עד 100), שכבה 1 היא עוצמה. זמן 0 הוא המדידה |
| `map-*.bin.gz` | עוצמה בלבד, 19×576×576. זמנים 0 עד 6 נמדדו, 7 עד 18 הם תחזית |

- עוצמה `b`: אפס הוא יבש, אחרת `0.1 * 10 ** ((b - 1) / 40)` מ"מ לשעה.
- הערך 255 הוא "אין נתונים", ואף פעם לא "יבש".
- שורה 0 היא הצפון. העמודות אחידות בקו האורך, והשורות אחידות ב-Web Mercator.

## הארכיון

התמונות המקוריות נמצאות ב-[Releases](../../releases), אחד לכל יום לפי שעון ישראל.

| הקובץ מתחיל ב- | סוג | תדירות | גודל בפיקסלים |
|---|---|---|---|
| `IMSRadar4GIS_` | המכ"ם הרגיל | 5 דקות | 940×940 |
| `radarComposite_` | המכ"ם המשולב | 10 דקות | 1122×1122 |

מבנה השם:

<div dir="ltr">

```text
IMSRadar4GIS_202612301025_0__1057718.png
             └─ scan time   └─ IMS image id
                Asia/Jerusalem
```

</div>

> **שים לב:** קובצי המכ"ם המשולב מגיעים מהמקור עם סיומת `gif`, אבל התוכן שלהם הוא PNG. כדאי לזהות את הסוג לפי התוכן.

הורדה של יום שלם, עם [GitHub CLI](https://cli.github.com):

<div dir="ltr">

```bash
gh release download radar-2026-12-30 --repo rotemmalky/tipa-engine --dir radar-2026-12-30
```

</div>

## פיתוח

Python 3.12. הארכיון משתמש רק בספרייה הסטנדרטית, והמנוע צריך את החבילות שב-[`requirements.txt`](requirements.txt).

<div dir="ltr">

```bash
git clone https://github.com/rotemmalky/tipa-engine.git
cd tipa-engine
pip install -r requirements.txt pytest
python -m pytest
python -m engine.run --out out   # one forecast, written to a folder
```

</div>

| הנתיב | תוכן |
|---|---|
| [`archive/ims.py`](archive/ims.py) | קריאת הרשימה של השירות המטאורולוגי, הורדה ובדיקת שלמות |
| [`archive/collect.py`](archive/collect.py) | הרצת איסוף אחת, מההתחלה עד הסוף |
| [`archive/report.py`](archive/report.py) | דוח רציפות: נכשל רק אם אבדה סריקה שפורסמה |
| [`archive/github.py`](archive/github.py) | שמירה ב-Releases ודיווח ב-Issues |
| [`engine/radar.py`](engine/radar.py) | תרגום צבעי התמונה למ"מ לשעה, לפי הסקאלה הרשמית |
| [`engine/motion.py`](engine/motion.py) | מדידת התנועה של הגשם והזזה שלו קדימה |
| [`engine/forecast.py`](engine/forecast.py) | סיכוי ועוצמה לשעה הקרובה |
| [`engine/combined.py`](engine/combined.py) | קריאת המכ"ם המשולב וסינון הפרעות |
| [`engine/amount.py`](engine/amount.py) | תיקון ראשון של העוצמה, לפי המכ"ם המשולב |
| [`engine/run.py`](engine/run.py) | הורדת התמונות האחרונות וכתיבת תחזית |
| [`phone/Nowcast.kt`](phone/Nowcast.kt) | אותו מנוע ב-Kotlin, בשביל האפליקציה |
| [`lab/`](lab) | ניסויי דיוק על הארכיון |
| [`timer/worker.js`](timer/worker.js) | טיימר חיצוני, לא חובה: Cloudflare Worker שמפעיל את האיסוף בזמן |
| [`tests/`](tests) | בדיקות אוטומטיות, רצות על כל עדכון של main ועל כל pull request |

## מקור הנתונים

נתוני המכ"ם: [השירות המטאורולוגי הישראלי](https://ims.gov.il). השירות המטאורולוגי אינו אחראי למידע המוצג כאן ואינו צד לפרסומו.

הפרויקט עצמאי ואינו קשור לשירות המטאורולוגי. אין להסתמך עליו לצורכי בטיחות או כתחליף לאזהרות רשמיות.

## רישיון

הקוד מופץ ברישיון [MIT](LICENSE). הרישיון אינו חל על תמונות המכ"ם, שכפופות ל[תנאי השימוש של השירות המטאורולוגי](https://ims.gov.il/he/termOfuse).

</div>

---

<p align="center">Copyright © 2026 Rotem Malky</p>
