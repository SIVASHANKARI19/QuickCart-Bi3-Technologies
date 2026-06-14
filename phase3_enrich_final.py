"""
QuickCart Phase 3 — AI Enrichment
Run this from inside your quickcart_feedback folder with venv active:
    python phase3_enrich_final.py

Requires:  pip install anthropic python-dotenv
           Get a free key at https://console.anthropic.com (no billing needed for free tier)
"""

import pandas as pd
import anthropic
import json
import time
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
MODEL = "claude-haiku-4-5-20251001"   # cheapest + fastest Haiku model
CONCURRENCY = 3                        # parallel calls (safe for free tier)
CHECKPOINT_EVERY = 50                  # save progress every N rows
CHECKPOINT_FILE = "enrichment_checkpoint.csv"
OUTPUT_FILE = "quickcart_enriched.csv"
INPUT_FILE = "quickcart_cleaned.csv"

VALID_CATEGORIES = {"Billing", "App Bug", "Delivery", "Staff/Support", "Other"}
VALID_SENTIMENTS = {"positive", "negative", "neutral"}

# ── Prompt ────────────────────────────────────────────────────────────────────
PROMPT_TEMPLATE = """Analyze this QuickCart customer feedback. Return ONLY a JSON object with:
- "sentiment": exactly one of: positive, negative, neutral
- "category": exactly one of: Billing, App Bug, Delivery, Staff/Support, Other
- "summary": one plain English sentence, max 12 words

Category guide:
  Billing       = payment issues, wrong charges, refunds, coupons
  App Bug       = crashes, errors, greyed-out UI, login problems
  Delivery      = late/missing/wrong orders, delivery person issues
  Staff/Support = customer service agents, support experience
  Other         = anything that does not clearly fit above

Detect TRUE sentiment from meaning — sarcasm like "Oh great, crashed again" = negative.
Return ONLY the JSON. No markdown, no backticks, no extra text.

Feedback: "{text}"

JSON:"""

# ── API call ──────────────────────────────────────────────────────────────────
client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

def enrich_row(args):
    idx, row = args
    text = str(row["feedback_text"]).strip()[:400].replace('"', "'")
    for attempt in range(3):
        try:
            msg = client.messages.create(
                model=MODEL,
                max_tokens=150,
                messages=[{"role": "user", "content": PROMPT_TEMPLATE.format(text=text)}]
            )
            raw = msg.content[0].text.strip()
            raw = raw.lstrip("```json").lstrip("```").rstrip("```").strip()
            data = json.loads(raw)
            sentiment = str(data.get("sentiment", "neutral")).lower().strip()
            category  = str(data.get("category",  "Other")).strip()
            summary   = str(data.get("summary",   "No summary")).strip()
            return idx, {
                **row.to_dict(),
                "sentiment": sentiment if sentiment in VALID_SENTIMENTS else "neutral",
                "category":  category  if category  in VALID_CATEGORIES else "Other",
                "summary":   summary
            }
        except anthropic.RateLimitError:
            wait = 20 * (attempt + 1)
            print(f"  [row {idx}] Rate limited — waiting {wait}s...")
            time.sleep(wait)
        except Exception as e:
            if attempt == 2:
                print(f"  [row {idx}] Failed after 3 attempts: {e}")
                return idx, {**row.to_dict(), "sentiment": "neutral", "category": "Other", "summary": "Processing failed"}
            time.sleep(5)

# ── Load data ─────────────────────────────────────────────────────────────────
df = pd.read_csv(INPUT_FILE)
print(f"Loaded {len(df)} rows from {INPUT_FILE}")

# Resume from checkpoint if it exists
done_ids = set()
checkpoint_rows = []
if os.path.exists(CHECKPOINT_FILE):
    cp = pd.read_csv(CHECKPOINT_FILE)
    done_ids = set(cp["id"].astype(str).tolist())
    checkpoint_rows = cp.to_dict("records")
    print(f"Resuming — {len(done_ids)} rows already done from checkpoint")

to_process = df[~df["id"].astype(str).isin(done_ids)].reset_index(drop=True)
print(f"Rows to process: {len(to_process)}\n")

# ── Main loop ─────────────────────────────────────────────────────────────────
results = list(checkpoint_rows)
tasks = [(i, row) for i, (_, row) in enumerate(to_process.iterrows())]
total = len(tasks)
done = 0

with ThreadPoolExecutor(max_workers=CONCURRENCY) as executor:
    futures = {executor.submit(enrich_row, t): t[0] for t in tasks}
    batch_results = {}

    for future in as_completed(futures):
        idx, result = future.result()
        batch_results[idx] = result
        results.append(result)
        done += 1
        pct = round(done / total * 100)

        if done % 10 == 0 or done == total:
            cat = result.get("category", "?")
            sent = result.get("sentiment", "?")
            summ = result.get("summary", "")[:55]
            print(f"  [{done}/{total}] {pct}% | {cat} | {sent} — {summ}")

        # Checkpoint save
        if done % CHECKPOINT_EVERY == 0:
            pd.DataFrame(results).to_csv(CHECKPOINT_FILE, index=False)
            print(f"  ✅ Checkpoint saved ({done} rows)")

        # Small pause to stay within free-tier rate limits
        time.sleep(0.4)

# ── Save final output ─────────────────────────────────────────────────────────
final = pd.DataFrame(results)
final.to_csv(OUTPUT_FILE, index=False)

print(f"\n{'='*55}")
print(f"✅ ENRICHMENT COMPLETE")
print(f"{'='*55}")
print(f"Total rows saved : {len(final)}")
print(f"Output file      : {OUTPUT_FILE}")
print(f"\nCategory breakdown:")
print(final["category"].value_counts().to_string())
print(f"\nSentiment breakdown:")
sv = final["sentiment"].value_counts()
for s, c in sv.items():
    print(f"  {s:<12}: {c:>4}  ({round(c/len(final)*100)}%)")
print(f"\nRating mismatches correctly handled : {(final['rating_flag'] == 'possible_mismatch').sum()} rows")
print(f"Processing failures                 : {(final['summary'] == 'Processing failed').sum()} rows")