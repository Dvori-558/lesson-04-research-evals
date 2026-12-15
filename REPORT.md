# דוח: Token Economics לסוכן המחקר

**שם:** דבורה גלוסקינוס וטלי כץ

כל המספרים: 30 משימות × 3 ניסיונות, `LLM_BACKEND=sim`, prompt `v4`, על ה־dataset שלנו ב־Langfuse (`research/ofek-regression`). `evals/my_tasks.jsonl` הוא הקובץ שכתבנו בשיעור 4, כך שההרצה המקומית וה־dataset ב־Langfuse זהים.

## איפה נמצא מה

הכול בריפו https://github.com/Dvori-558/lesson-04-research-evals:
- **branch בשם `lesson-05`** (https://github.com/Dvori-558/lesson-04-research-evals/tree/lesson-05): ההגשה של שיעור 5. כל הקוד והדוח הזה. ב־branch הזה `ACTIVE = "baseline"`, המצב בפרודקשן לפני השינוי, כי ה־PR הראשון של חלק 5 הוא זה שמשנה אותו.
- **`main`**: ההגשה של שיעור 4, בלי שום שינוי.
- **שני ה־PRs של חלק 5** נפתחו לתוך `lesson-05` ולא לתוך `main`, כדי לא לשנות את ההגשה של שיעור 4.

הקבצים ששינינו בשיעור הזה:

| קובץ | מה שינינו | שלב |
|---|---|---|
| `research/llm.py` | `build_request`: שני ה־breakpoints של ה־cache | 2a |
| `research/prompts.py` | מזהה הריצה והשעה עברו מתחילת ה־system prompt ל־`first_message` | 2b |
| `research/router.py` | `route` (כללי ה־router) ו־`needs_escalation` (הבדיקות של ה־cascade) | 3b, 3c |
| `research/configs.py` | `ACTIVE = "routed"`, ב־PR שעבר | 4, 6 |
| `gate.py` | `check`: כלל התקציב מחלק `perf` | 6 |
| `evals/my_tasks.jsonl` | המשימות שכתבנו בשיעור 4 | 0 |
| `baseline.json` | נוצר מ־`gate.py --config routed --approve` | 6 |

## חלק 1: לפני השינוי

| | baseline |
|---|---|
| עלות לתשובה ($) | 0.0161 |
| p50 / p95 (שניות) | 9.0 / 14.5 |
| task_pass_rate | 0.97 |

כמה קריאות למודל יש בריצה טיפוסית, ולמה ה־input של הקריאה האחרונה גדול מזה של הראשונה?

בריצה טיפוסית יש 3 קריאות: search, אחר כך fetch, ואז כתיבת התשובה. ב־s01, למשל, ה־input היה 973, 1,412 ו־2,953 tokens. המודל לא זוכר כלום בין קריאות, ולכן כל קריאה שולחת מחדש את כל מה שהיה לפניה: tools, system prompt (כולל הקטלוג), השאלה, וכל ה־tool_use וה־tool_result הקודמים. הקריאה השלישית כוללת גם את תוצאות החיפוש וגם את הטקסט המלא של המסמכים שנפתחו ב־fetch, ולכן היא הגדולה ביותר. בלי cache משלמים מחיר מלא על אותו prefix שלוש פעמים.

אם הסוכן עונה על 2,000 שאלות ביום, כמה זה עולה בחודש?

0.0161 × 2,000 × 30 ≈ **$966 בחודש** (בערך $11,600 בשנה).

## חלק 2: Prompt caching

| | baseline | cached-before-fix | cached |
|---|---|---|---|
| עלות לתשובה ($) | 0.0161 | 0.0126 (‎-22%) | 0.0104 (‎-36%) |
| cache (חלק ה־input מה־cache) | 0% | 47% | 64% |
| prefix | 0% | 0% | 99% |
| p50 / p95 | 9.0 / 14.5 | 8.7 / 13.9 | 8.6 / 13.8 |

מה שבר את ה־cache, איך מצאנו את זה, ואיך תיקנו בלי לאבד את המידע?

ב־`research/prompts.py`, `system_prompt` הדביקה את `header(run_id)` **לתחילת** ה־system prompt: `מזהה ריצה: <run_id> · <datetime.now()>`. מזהה הריצה והשעה שונים בכל ריצה. ה־cache מתאים prefix מדויק מההתחלה, ולכן כבר ה־tokens הראשונים של ה־system היו שונים, ואף ריצה לא יכלה לקרוא את tools + system שריצה אחרת כתבה. מכאן `prefix = 0%`. ה־cache שעבד לפני התיקון (47%) היה רק בתוך אותה ריצה: הקריאות השנייה והשלישית קראו את מה שהראשונה כתבה.

התיקון: ה־system prompt עכשיו זהה בכל ריצה (`V3 + catalog + FORMAT`), והשורה של צוות הלוגים עברה ל־`first_message`, לסוף הודעת המשתמש הראשונה: `<השאלה>\n\n(מזהה ריצה: … · …)`. היא נמצאת אחרי ה־breakpoint של ה־system, ולכן היא לא שוברת את ה־prefix המשותף, והמידע עדיין נשלח בכל ריצה ונשמר ב־trace. baseline לא השתנה מהתיקון: אותה איכות ואותה עלות.

ב־`build_request` (‏`research/llm.py`) הוספנו את שני ה־breakpoints: `system` הוא רשימה עם בלוק טקסט אחד שנושא `cache_control: {"type": "ephemeral"}`, ו־`req["cache_control"] = {"type": "ephemeral"}` ברמת הבקשה.

למה ה־cache חסך הרבה כסף ומעט זמן?

ב־Sonnet, קריאה מה־cache עולה $0.10 למיליון במקום $2, אבל ה־output עולה $10 למיליון ולא מושפע מה־cache. בזמן, רוב הקריאה הוא כתיבת ה־output: 100 עד 170 tokens במהירות 75 tokens לשנייה הם 1.3 עד 2.3 שניות. עיבוד input לוקח 0.12 שניות לכל 1,000 tokens, כלומר פחות מ־0.4 שניות גם בקריאה השלישית. ה־cache מקצר רק את החלק הקטן הזה (פי 10), ולכן p50 ירד רק מ־9.0 ל־8.6 שניות. יש גם מחיר: כתיבה ל־cache עולה $2.50 למיליון, יותר מ־input רגיל, ולכן החיסכון הוא 36% ולא 64%.

## חלק 3: Model routing

| | cached | haiku | opus | routed | cascade |
|---|---|---|---|---|---|
| עלות לתשובה ($) | 0.0104 | 0.0005 | 0.0207 | 0.0075 | 0.0022 |
| p95 | 13.8 | 5.6 | 20.2 | 13.8 | 15.2 |
| task_pass_rate | 0.97 | 0.83 | 0.97 | 0.97 | 0.97 |
| חלק התשובות מ־Haiku | 0% | 100% | 0% | 33% | 86% |

באילו קטגוריות Haiku נכשל? שתי משימות שקראנו, ומה השתבש בכל אחת.

Haiku ירד ב־synthesis (מ־1.00 ל־0.50) וב־stale (מ־1.00 ל־0.60). המשימות שנכשלות ב־Haiku ועוברות ב־Sonnet הן y01, m05, t01 ו־m07.

- **t01** ("מה המחיר של אופק E5 בגימור בסיסי?"): Haiku פתח את שני המחירונים וציטט גם את `price-list-2024`, שהוחלף: "גימור בסיסי 174,900". זה בדיוק `must_not_say`. Haiku מפספס בחצי מהמקרים את הכלל "בתוקף". m07 (צבע מטאלי) נכשל באותה דרך: "2,200 ש״ח" ממחירון 2024.
- **m05** (מחיר E7 בגימור מלא, מחיר עמדת טעינה, ותדירות טיפול): שאלה בשלושה חלקים, ו־Haiku חיפש אותה כשאלה אחת. הוא לא מצא משפט אחד שעונה על הכול, וכתב "לא מצאתי מקור רשמי" לכל השאלה. y01 נכשל מאותה סיבה: ענה רק על עמדת הטעינה. Haiku מתעלם מ"כל חלקי השאלה".

Opus: אותו pass rate כמו Sonnet (0.97) ואותו groundedness, והוא עולה פי 2 מ־`cached` ואיטי יותר (p95 של 20.2 שניות, מעל 15). הוא לא שווה את המחיר בסוכן הזה.

כללי ה־router שלנו, ולמה כל כלל:

`route` (‏`research/router.py`) מסתכלת רק על טקסט השאלה. Sonnet אם אחד מהכללים מתקיים, אחרת Haiku:
1. **כמה חלקים** (`split_parts` מחזירה יותר מחלק אחד): Haiku עונה רק על חלק אחד (y01, m05).
2. **השוואה** (`בין`, `לעומת`, `הבדל`, `שונה`, `השתנה`, `מול`, `השוואה`...): צריך למצוא שני צדדים, כמו שאלה בשני חלקים.
3. **נושא שיש לו מסמך שהוחלף** (`מחיר`, `עולה`, `עלות`, `ש״ח`, `דמי`, `תשלום`, `תוספת`, `אחריות`, `מדיניות`, `היום`, `עדכני`...): במאגר יש `price-list-2024` ו־`warranty-2023` שהוחלפו, ו־Haiku מצטט אותם (t01, m07).

התוצאה: 10 מתוך 30 שאלות הולכות ל־Haiku (s01, s02, s04, m01, b02, m08, m09, u02, u03, u04: שאלות מפרט פשוטות ושאלות בלי מקור). האיכות זהה ל־`cached` בכל קטגוריה, והעלות נמוכה ב־28% מ־`cached`. הכללים שמרניים: גם שאלות שהיו עוברות ב־Haiku (u01, m10) הולכות ל־Sonnet בגלל המילה "עולה".

הבדיקות ב־cascade, וכמה שאלות עברו ל־Sonnet:

`needs_escalation` בודקת רק מה שהריצה רשמה (`citations`, `fetched`, `report`):
1. ציטוט של מסמך שלא נפתח ב־fetch.
2. ציטוט של מסמך `superseded`, כשהשאלה לא שואלת על השנה שלו (אותו כלל כמו "בתוקף").
3. שאלה בכמה חלקים, ובתשובה פחות טענות מחלקים.
4. שאלת השוואה עם פחות משתי טענות.
5. אין ציטוטים ואין "לא מצאתי מקור רשמי" מפורש.

14% מהריצות עברו ל־Sonnet: 13 מתוך 90, ב־6 משימות. y01 ו־m05 בכל 3 הניסיונות ("3 parts, 2 claims" ו־"3 parts, 1 claims"), m07 בכל 3, ו־t01, t02, t03 בחלק מהניסיונות, כולן על "cites superseded". האיכות נשמרה (0.97), והעלות נמוכה ב־86% מ־baseline. אבל p95 עלה ל־15.2 שניות: ריצה שמוסלמת משלמת פעמיים בזמן (Haiku ואחר כך Sonnet), והריצות האיטיות ביותר הן בדיוק y01 ו־m05 המוסלמות (עד 19 שניות).

## חלק 4: ההחלטה

הפלט של `compare_configs.py ... --max-p95 15`:

```
The decision
  baseline                     allowed
  cached-before-fix            allowed
  cached                       allowed
  haiku              ◆ Pareto  out: pass rate 0.83 < 0.97 − 0.03; category drop: stale 1.00→0.60, synthesis 1.00→0.50
  opus                         out: p95 20.2s > 15.0s
  routed                       allowed
  cascade            ◆ Pareto  out: p95 15.2s > 15.0s
→ routed: the cheapest allowed configuration, 53% cheaper than baseline.
```

איזו תצורה בחרנו, כמה היא חוסכת, ומה היינו בודקות לפני שמעבירים אותה לפרודקשן עם Claude אמיתי?

**`routed`**: $0.0075 לתשובה במקום $0.0161, חיסכון של 53%, כלומר עמידה ביעד של חצי. pass rate נשאר 0.97, כל הקטגוריות זהות ל־baseline, ו־p95 ירד מ־14.5 ל־13.8 שניות. בחודש: בערך $450 במקום $966. `ACTIVE` ב־`research/configs.py` הוא עכשיו `"routed"`.

`cascade` זולה יותר (‎-86%), אבל נפסלה על p95 של 15.2 שניות, 0.2 שניות מעל הגבול. כדי שתעבור, צריך להוריד את זמן ההסלמה. למשל, לשלוח שאלות בכמה חלקים ישר ל־Sonnet (כלל 1 של ה־router), כי ב־cascade הן תמיד מוסלמות.

לפני פרודקשן עם Claude אמיתי היינו בודקות:
- **שכללי ה־router תופסים את הטעויות של Haiku האמיתי.** ב־sim הטעויות של Haiku ידועות מראש (superseded, חלקים חסרים). Claude Haiku אמיתי טועה אחרת, ולכן צריך להריץ את ה־dataset על Claude אמיתי (קודם עם `--only` ו־`--trials 1`) ולקרוא את התשובות של Haiku שנכשלו.
- **שהמילים בכללים מכסות שאלות אמיתיות.** הכללים נכתבו לפי 30 שאלות. כדאי לבדוק על שאלות מה־traces של פרודקשן כמה הולכות ל־Haiku, ואם יש ניסוחים שהכללים מפספסים.
- **שה־cache באמת נקרא:** ב־Langfuse, `cache_read_input_tokens` גדול מ־0 בקריאה הראשונה של ריצה שנייה. ה־cache נפרד לכל מודל, ויש לו TTL של 5 דקות: בשעות שקטות ה־prefix לא יישאר חם.
- **p95 אמיתי:** ב־API אמיתי יש תורים ו־rate limits, וצריך לוודא שהזנב נשאר מתחת ל־15 שניות.
- **שצוות הלוגים מקבל את מזהה הריצה** מהמקום החדש (הודעת המשתמש הראשונה, וה־trace), ולא מחפש אותו ב־system prompt.

**קישורים ל־experiments ב־Langfuse:**
- baseline: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=a0151061f534ce35
- cached-before-fix: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=86d4e765f97cd375
- cached: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=90cd3047697ad0b1
- haiku: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=bed9510191d4d9aa
- opus: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=7b06f8fb028021af
- routed: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=3758299b572e04e4
- cascade: https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=1d17d2f51dbfdbec

**קישור להשוואה:** 
https://cloud.langfuse.com/project/cmx3f6u7g01bkad0d3bbxa084/experiments/results?baseline=86d4e765f97cd375&c=1d17d2f51dbfdbec&c=3758299b572e04e4&c=7b06f8fb028021af&c=bed9510191d4d9aa&c=90cd3047697ad0b1&c=a0151061f534ce35

![השוואת ה־experiments ב־Langfuse](screenshots/langfuse-compare.png)


## חלק 5 (אתגר): שער תקציב

`check` ב־`gate.py` עוברת על כל כלל בחלק `perf` של `thresholds.json`. ערך חסר (או לא מספר / NaN) נחשב כישלון, וגם ערך מעל `max`. גם כלל בלי `max` נחשב כישלון, כדי שהשער ייכשל סגור.

- הפלט של `gate.py --config baseline`, השורה שחסמה: `| cost_per_task | 0.01609 ❌ | ≤ 0.008 |` → `GATE FAILED: cost_per_task: 0.01609 > 0.008 (budget)`
- `gate.py --config routed --approve`: עובר (עלות $0.00751, p95 13.85, pass 0.967), ונשמר `baseline.json` (29 מתוך 30 משימות עוברות ב־routed).
- PR שעבר (`ACTIVE = "routed"`): https://github.com/Dvori-558/lesson-04-research-evals/pull/3. ה־check ‏`gate` עבר ב־GitHub Actions: `cost_per_task` 0.00751 ≤ 0.008, **Passed**.
- PR שנחסם (`ACTIVE = "haiku"`): https://github.com/Dvori-558/lesson-04-research-evals/pull/4. ה־check ‏`gate` נכשל, וה־action כתב את הציונים בהערה ב־PR. כלל העלות עובר ($0.0005), אבל האיכות וה־regression חוסמים: `must_not_say: 0.922 < 0.95; vital_covered: 0.847 < 0.85; task_pass_rate: 0.833 < 0.9; baseline: passed in routed (approved), fail now: y01, t01, m05, m07`.
