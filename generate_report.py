"""
QuickCart — Generate Excel Report
Reads quickcart_enriched.csv and produces quickcart_feedback_report.xlsx
Run standalone: python generate_report.py
Called by    : pipeline.py (Step 3)
"""

import pandas as pd
import sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

# ── Config ────────────────────────────────────────────────────────────────────
INPUT_FILE  = "quickcart_enriched.csv"
OUTPUT_FILE = "quickcart_feedback_report.xlsx"

# ── Load data ─────────────────────────────────────────────────────────────────
df = pd.read_csv(INPUT_FILE)
print(f"   Loaded {len(df)} rows from {INPUT_FILE}")

top5        = df["category"].value_counts().head(5)
sent        = df["sentiment"].value_counts()
sent_pct    = (df["sentiment"].value_counts(normalize=True) * 100).round(1)
neg_by_cat  = df[df["sentiment"] == "negative"]["category"].value_counts()

# ── Styles ────────────────────────────────────────────────────────────────────
def make_border():
    thin = Side(style="thin", color="B0C4D8")
    return Border(left=thin, right=thin, top=thin, bottom=thin)

BORDER        = make_border()
HEADER_FILL   = PatternFill("solid", start_color="1F4E79")
SUBHEAD_FILL  = PatternFill("solid", start_color="2E75B6")
ALT_FILL      = PatternFill("solid", start_color="D6E4F0")
WHITE_FILL    = PatternFill("solid", start_color="FFFFFF")
HEADER_FONT   = Font(bold=True, color="FFFFFF", name="Arial", size=11)
SUBHEAD_FONT  = Font(bold=True, color="FFFFFF", name="Arial", size=10)
BODY_FONT     = Font(name="Arial", size=10)
BOLD_FONT     = Font(bold=True, name="Arial", size=10)
CENTER        = Alignment(horizontal="center", vertical="center")
LEFT          = Alignment(horizontal="left", vertical="center", wrap_text=True)

def hdr(cell, text):
    cell.value = text; cell.font = HEADER_FONT
    cell.fill = HEADER_FILL; cell.alignment = CENTER; cell.border = BORDER

def sub(cell, text):
    cell.value = text; cell.font = SUBHEAD_FONT
    cell.fill = SUBHEAD_FILL; cell.alignment = CENTER; cell.border = BORDER

def cel(cell, value, bold=False, align=None, fill=None):
    cell.value = value
    cell.font  = BOLD_FONT if bold else BODY_FONT
    cell.alignment = align or CENTER
    cell.fill  = fill or WHITE_FILL
    cell.border = BORDER

# ══════════════════════════════════════════════════════════════════════════════
# SHEET 1 — Summary Dashboard
# ══════════════════════════════════════════════════════════════════════════════
wb  = Workbook()
ws1 = wb.active
ws1.title = "Summary Dashboard"

# Title
ws1.merge_cells("A1:F1")
c = ws1["A1"]
c.value = "QuickCart — Customer Feedback Analysis Report"
c.font  = Font(bold=True, color="FFFFFF", name="Arial", size=14)
c.fill  = PatternFill("solid", start_color="0D2137")
c.alignment = CENTER
ws1.row_dimensions[1].height = 32

ws1.merge_cells("A2:F2")
c = ws1["A2"]
c.value = f"Total Feedback Records: {len(df):,}  |  Source: {INPUT_FILE}"
c.font  = Font(italic=True, name="Arial", size=10, color="444444")
c.alignment = CENTER
ws1.row_dimensions[2].height = 18
ws1.row_dimensions[3].height = 10

# ── Top 5 Categories ──
ws1.merge_cells("A4:C4")
hdr(ws1["A4"], "TOP 5 CATEGORIES BY VOLUME")
ws1.row_dimensions[4].height = 22

for col, h in zip(["A","B","C"], ["Rank","Category","Feedback Count"]):
    sub(ws1[f"{col}5"], h)
ws1.row_dimensions[5].height = 18

for i, (cat, cnt) in enumerate(top5.items(), start=1):
    r    = 5 + i
    fill = ALT_FILL if i % 2 == 0 else WHITE_FILL
    cel(ws1[f"A{r}"], f"#{i}", fill=fill)
    cel(ws1[f"B{r}"], cat,  bold=True, align=LEFT, fill=fill)
    cel(ws1[f"C{r}"], cnt,  fill=fill)
    ws1.row_dimensions[r].height = 18

ws1.row_dimensions[11].height = 10

# ── Sentiment Breakdown ──
ws1.merge_cells("A12:D12")
hdr(ws1["A12"], "SENTIMENT BREAKDOWN")
ws1.row_dimensions[12].height = 22

for col, h in zip(["A","B","C","D"], ["Sentiment","Count","Percentage (%)","Signal"]):
    sub(ws1[f"{col}13"], h)
ws1.row_dimensions[13].height = 18

SENT_COLORS  = {"negative":"FFD7D7","positive":"D7F0D7","neutral":"FFF4CC"}
SENT_SIGNALS = {"negative":"[WARN] Needs Attention","positive":"[OK] Good","neutral":"[ ] Observe"}

for i, s in enumerate(["negative","positive","neutral"], start=1):
    r    = 13 + i
    fill = PatternFill("solid", start_color=SENT_COLORS[s])
    count = int(sent.get(s, 0))
    pct   = float(sent_pct.get(s, 0.0))
    cel(ws1[f"A{r}"], s.capitalize(),     bold=True, fill=fill)
    cel(ws1[f"B{r}"], count,              fill=fill)
    cel(ws1[f"C{r}"], f"{pct}%",          fill=fill)
    cel(ws1[f"D{r}"], SENT_SIGNALS[s],    fill=fill)
    ws1.row_dimensions[r].height = 18

ws1.row_dimensions[17].height = 10

# ── Negative by Category ──
ws1.merge_cells("A18:D18")
hdr(ws1["A18"], "NEGATIVE FEEDBACK BY CATEGORY")
ws1.row_dimensions[18].height = 22

for col, h in zip(["A","B","C","D"], ["Category","Negative Count","% of Total Negatives","Priority"]):
    sub(ws1[f"{col}19"], h)
ws1.row_dimensions[19].height = 18

total_neg  = int(sent.get("negative", 1))
priorities = ["[!!] Critical","[!!] Critical","[!] High","[~] Medium","[+] Low"]

for i, (cat, cnt) in enumerate(neg_by_cat.items(), start=1):
    r    = 19 + i
    fill = ALT_FILL if i % 2 == 0 else WHITE_FILL
    pct  = f"{round(cnt / total_neg * 100, 1)}%"
    pri  = priorities[i-1] if i <= len(priorities) else "—"
    cel(ws1[f"A{r}"], cat,  bold=True, align=LEFT, fill=fill)
    cel(ws1[f"B{r}"], int(cnt), fill=fill)
    cel(ws1[f"C{r}"], pct,  fill=fill)
    cel(ws1[f"D{r}"], pri,  fill=fill)
    ws1.row_dimensions[r].height = 18

ws1.column_dimensions["A"].width = 20
ws1.column_dimensions["B"].width = 26
ws1.column_dimensions["C"].width = 20
ws1.column_dimensions["D"].width = 22

# ══════════════════════════════════════════════════════════════════════════════
# SHEET 2 — Category Examples
# ══════════════════════════════════════════════════════════════════════════════
ws2 = wb.create_sheet("Category Examples")
ws2.merge_cells("A1:C1")
c = ws2["A1"]
c.value = "Representative Examples per Top 5 Category"
c.font  = Font(bold=True, color="FFFFFF", name="Arial", size=13)
c.fill  = PatternFill("solid", start_color="0D2137")
c.alignment = CENTER
ws2.row_dimensions[1].height = 28

for col, h in zip(["A","B","C"], ["Category","Example Summary","Sentiment"]):
    sub(ws2[f"{col}2"], h)
ws2.row_dimensions[2].height = 18

SENT_FILLS = {
    "negative": PatternFill("solid", start_color="FFD7D7"),
    "positive": PatternFill("solid", start_color="D7F0D7"),
    "neutral":  PatternFill("solid", start_color="FFF4CC"),
}

row = 3
for cat in top5.index.tolist():
    examples = df[df["category"] == cat][["summary","sentiment"]].dropna().head(3)
    for _, ex in examples.iterrows():
        s    = str(ex["sentiment"]).lower()
        fill = SENT_FILLS.get(s, WHITE_FILL)
        cel(ws2[f"A{row}"], cat,                bold=True, align=LEFT, fill=fill)
        cel(ws2[f"B{row}"], str(ex["summary"])[:200], align=LEFT, fill=fill)
        cel(ws2[f"C{row}"], s.capitalize(),     fill=fill)
        ws2.row_dimensions[row].height = 24
        row += 1

ws2.column_dimensions["A"].width = 20
ws2.column_dimensions["B"].width = 70
ws2.column_dimensions["C"].width = 14

# ══════════════════════════════════════════════════════════════════════════════
# SHEET 3 — Key Insights
# ══════════════════════════════════════════════════════════════════════════════
ws3 = wb.create_sheet("Key Insights")
ws3.merge_cells("A1:B1")
c = ws3["A1"]
c.value = "Key Insights & Recommendations"
c.font  = Font(bold=True, color="FFFFFF", name="Arial", size=13)
c.fill  = PatternFill("solid", start_color="0D2137")
c.alignment = CENTER
ws3.row_dimensions[1].height = 28

sub(ws3["A2"], "Insight")
sub(ws3["B2"], "Details")
ws3.row_dimensions[2].height = 20

# Build dynamic insights from actual data
neg_pct      = float(sent_pct.get("negative", 0))
top_cat      = top5.index[0]
top_cat_cnt  = int(top5.iloc[0])
most_neg_cat = neg_by_cat.index[0] if len(neg_by_cat) > 0 else "N/A"
most_neg_cnt = int(neg_by_cat.iloc[0]) if len(neg_by_cat) > 0 else 0
most_neg_tot = int(df[df["category"] == most_neg_cat].shape[0])
most_neg_pct = round(most_neg_cnt / most_neg_tot * 100) if most_neg_tot > 0 else 0

# Best category = lowest negative ratio
best_cat = None
best_ratio = 1.0
for cat in top5.index:
    cat_total = int(df[df["category"] == cat].shape[0])
    cat_neg   = int(df[(df["category"] == cat) & (df["sentiment"] == "negative")].shape[0])
    ratio     = cat_neg / cat_total if cat_total > 0 else 1.0
    if ratio < best_ratio:
        best_ratio = ratio
        best_cat   = cat

insights = [
    ("[!!] Overall Sentiment",
     f"{neg_pct}% of all feedback is negative — requires immediate management attention across departments."),
    (f"[PKG] #{1} Feedback Driver: {top_cat}",
     f"{top_cat_cnt} records ({round(top_cat_cnt/len(df)*100,1)}%) relate to {top_cat}. This is the highest volume category."),
    (f"[WARN] Most Negative Category: {most_neg_cat}",
     f"{most_neg_cnt} of {most_neg_tot} {most_neg_cat} records ({most_neg_pct}%) are negative — highest urgency for fixes."),
    (f"[OK] Relative Bright Spot: {best_cat}",
     f"{best_cat} has the lowest negative ratio among top categories ({round(best_ratio*100)}% negative) — study what's working here."),
    ("[LIST] Recommended Actions",
     f"1. Prioritize fixing {most_neg_cat} issues ({most_neg_pct}% negative)\n"
     f"2. Investigate root causes in {top_cat} (highest volume)\n"
     f"3. Replicate success patterns from {best_cat}\n"
     f"4. Set up weekly pipeline runs to track improvement"),
]

for i, (title, detail) in enumerate(insights, start=3):
    fill = ALT_FILL if i % 2 == 0 else WHITE_FILL
    cel(ws3[f"A{i}"], title,  bold=True, align=LEFT, fill=fill)
    cel(ws3[f"B{i}"], detail, align=Alignment(horizontal="left", vertical="center", wrap_text=True), fill=fill)
    ws3.row_dimensions[i].height = 52

ws3.column_dimensions["A"].width = 36
ws3.column_dimensions["B"].width = 72

# ── Save ──────────────────────────────────────────────────────────────────────
wb.save(OUTPUT_FILE)
print(f"   [OK] Report saved → {OUTPUT_FILE}  ({len(df):,} rows, {len(top5)} categories)")