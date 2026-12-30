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

**טיפה** היא אפליקציית Android שמטרתה להתריע לפני שמתחיל לרדת גשם במקום שבו אתה נמצא. כאן נמצא הצד שרץ בענן: איסוף תמונות המכ"ם של השירות המטאורולוגי הישראלי, ומנוע שמחשב מהן תחזית לשעה הקרובה.

הכול רץ על GitHub Actions, בלי שרת לתחזק ובלי מקורות נתונים בתשלום.

## מצב הפרויקט

| הרכיב | מה הוא עושה | מצב |
|---|---|---|
| **ארכיון המכ"ם** | שומר כל תמונת מכ"ם שמתפרסמת | פעיל |
| **מנוע התחזית** | סיכוי ועוצמה לכל נקודה, עד 60 דקות קדימה | בפיתוח, ב-branch [`engine`](../../tree/engine) |
| **אפליקציית Android** | מסך ראשי, מפה והתראות | בפיתוח |

> **דיוק:** הדיוק של התחזית עוד לא נמדד על מספיק ימי גשם. תוצאות יתפרסמו כאן רק אחרי שיימדדו מול מה שירד בפועל.

## איך זה עובד

```mermaid
flowchart LR
    IMS["השירות המטאורולוגי<br/>רשימת תמונות ציבורית"] --> C["איסוף<br/>כל 10 דקות"]
    C --> V{"התמונה<br/>שלמה?"}
    V -- כן --> R[("ארכיון<br/>Release לכל יום")]
    V -- לא --> N["ניסיון נוסף<br/>בהרצה הבאה"]
    IMS -.-> E["מנוע התחזית<br/>בפיתוח"]
    E -.-> A["אפליקציית Android<br/>בפיתוח"]
```

השירות המטאורולוגי מציג רק את השעתיים האחרונות, ולכן תמונה שלא נשמרה בזמן אבודה. האיסוף בנוי סביב זה:

- **השלמה עצמית.** כל הרצה שומרת את כל מה שחסר מהרשימה, ולא רק את התמונה האחרונה. הרצה שהתעכבה או נמחקה מושלמת בזו שאחריה.
- **בדיקת שלמות.** כל קובץ נבדק עד הסוף לפני השמירה. קובץ קטוע או פגום לא נכנס לארכיון.
- **זיהוי תקלות.** אם שעה שלמה אין תמונה חדשה, נפתח Issue אחד, והוא נסגר לבד כשהאיסוף חוזר. גם חשד לחור בארכיון נרשם כ-Issue.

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

הארכיון כתוב ב-Python 3.12 ומשתמש רק בספרייה הסטנדרטית.

<div dir="ltr">

```bash
git clone https://github.com/rotemmalky/tipa-engine.git
cd tipa-engine
pip install pytest
pytest
```

</div>

| הנתיב | תוכן |
|---|---|
| [`archive/ims.py`](archive/ims.py) | קריאת הרשימה של השירות המטאורולוגי, הורדה ובדיקת שלמות |
| [`archive/collect.py`](archive/collect.py) | הרצת איסוף אחת, מההתחלה עד הסוף |
| [`archive/report.py`](archive/report.py) | דוח רציפות: אילו סריקות חסרות |
| [`archive/github.py`](archive/github.py) | שמירה ב-Releases ודיווח ב-Issues |
| [`tests/`](tests) | בדיקות אוטומטיות, רצות על כל עדכון של main ועל כל pull request |

## מקור הנתונים

נתוני המכ"ם: [השירות המטאורולוגי הישראלי](https://ims.gov.il). השירות המטאורולוגי אינו אחראי למידע המוצג כאן ואינו צד לפרסומו.

הפרויקט עצמאי ואינו קשור לשירות המטאורולוגי. אין להסתמך עליו לצורכי בטיחות או כתחליף לאזהרות רשמיות.

## רישיון

הקוד מופץ ברישיון [MIT](LICENSE). הרישיון אינו חל על תמונות המכ"ם, שכפופות ל[תנאי השימוש של השירות המטאורולוגי](https://ims.gov.il/he/termOfuse).

</div>

---

<p align="center">Copyright © 2026 Rotem Malky</p>
