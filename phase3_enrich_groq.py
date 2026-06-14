"""
QuickCart Phase 3 — AI Enrichment using Groq (Free)
Run: python phase3_enrich_groq.py
"""

import pandas as pd
import json
import time
import os
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
MODEL = "llama-3.1-8b-instant"
CHECKPOINT_FILE = "enrichment_checkpoint.csv"
OUTPUT_FILE = "quickcart_enriched.csv"
INPUT_FILE = "quickcart_cleaned.csv"
DELAY = 2.5  # seconds between calls (free tier = 30 req/min)

VALID_CATEGORIES = {"Billing", "App Bug", "Delivery", "Staff/Support", "Other"}
VALID_SENTIMENTS = {"positive", "negative", "neutral"}

client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# ── Prompt ────────────────────────────────────────────────────────────────────
def build_prompt(text):
    return f"""Analyze this QuickCart customer feedback. Return ONLY a JSON object with exactly:
- "sentiment": one of: positive, negative, neutral
- "category": one of: Billing, App Bug, Delivery, Staff/Support, Other
- "summary": one plain English sentence, max 12 words

Category guide:
  Billing       = payment issues, wrong charges, refunds, coupons
  App Bug       = crashes, errors, greyed-out UI, login problems
  Delivery      = late/missing/wrong orders, delivery person issues
  Staff/Support = customer service agents, support experience
  Other         = anything that does not clearly fit above

Detect TRUE sentiment even in sarcasm. "Oh great, crashed again" = negative.
Return ONLY the JSON object. No markdown, no backticks, no explanation.

Feedback: "{text}"

JSON:"""

# ── Enrich one row ────────────────────────────────────────────────────────────
def enrich(text, retries=3):
    text = str(text).strip()[:400].replace('"', "'")
    for attempt in range(retries):
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                max_tokens=150,
                temperature=0.1,
                messages=[{"role": "user", "content": build_prompt(text)}]
            )
            raw = resp.choices[0].message.content.strip()
            raw = raw.lstrip("```json").lstrip("```").rstrip("```").strip()
            data = json.loads(raw)
            sentiment = str(data.get("sentiment", "neutral")).lower().strip()
            category  = str(data.get("category",  "Other")).strip()
            summary   = str(data.get("summary",   "No summary")).strip()
            return (
                sentiment if sentiment in VALID_SENTIMENTS else "neutral",
                category  if category  in VALID_CATEGORIES else "Other",
                summary
            )
        except Exception as e:
            if attempt < retries - 1:
                time.sleep(5)
            else:
                print(f"    Failed: {e}")
                return "neutral", "Other", "Processing failed"

# ── Load data ─────────────────────────────────────────────────────────────────
df = pd.read_csv(INPUT_FILE)
print(f"Loaded {len(df)} rows from {INPUT_FILE}")

# Resume from checkpoint if exists
done_ids = set()
results = []
if os.path.exists(CHECKPOINT_FILE):
    cp = pd.read_csv(CHECKPOINT_FILE)
    done_ids = set(cp["id"].astype(str).tolist())
    results = cp.to_dict("records")
    print(f"Resuming — {len(done_ids)} rows already done")

to_process = cleaned[~cleaned["id"].astype(str).isin(done_ids)]
# Still skip rows already present in checkpoint
to_process = to_process[
    ~to_process["id"].astype(str).isin(done_ids)
].reset_index(drop=True)
total = len(to_process)
print(f"Rows to process: {total}")
print(f"Estimated time : ~{round(total * DELAY / 60)} minutes\n")

# ── Main loop ─────────────────────────────────────────────────────────────────
for i, (_, row) in enumerate(to_process.iterrows()):
    sentiment, category, summary = enrich(row["feedback_text"])

    results.append({
        "id":            row["id"],
        "timestamp":     row["timestamp"],
        "source":        row["source"],
        "rating":        row["rating"],
        "rating_flag":   row["rating_flag"],
        "feedback_text": row["feedback_text"],
        "sentiment":     sentiment,
        "category":      category,
        "summary":       summary
    })

    # Progress every 10 rows
    if (i + 1) % 10 == 0 or (i + 1) == total:
        pct = round((i + 1) / total * 100)
        print(f"  [{i+1}/{total}] {pct}% | {category} | {sentiment} — {summary[:55]}")

    # Checkpoint every 50 rows
    if (i + 1) % 50 == 0:
        pd.DataFrame(results).to_csv(CHECKPOINT_FILE, index=False)
        print(f"  ✅ Checkpoint saved ({i+1} rows)")

    time.sleep(DELAY)

# ── Save final output ─────────────────────────────────────────────────────────
final = pd.DataFrame(results)
final.to_csv(OUTPUT_FILE, index=False)

print(f"\n{'='*55}")
print(f"✅ ENRICHMENT COMPLETE")
print(f"{'='*55}")
print(f"Total rows      : {len(final)}")
print(f"Output file     : {OUTPUT_FILE}")
print(f"\nCategory breakdown:")
print(final["category"].value_counts().to_string())
print(f"\nSentiment breakdown:")
sv = final["sentiment"].value_counts()
for s, c in sv.items():
    print(f"  {s:<12}: {c:>4}  ({round(c/len(final)*100)}%)")
print(f"\nFailed rows     : {(final['summary'] == 'Processing failed').sum()}")