import os
import time
import json
import re
import pandas as pd
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler
from groq import Groq
from dotenv import load_dotenv

load_dotenv()

# ── Config ─────────────────────────────────────────────────────────────────────
RAW_FILE        = "customer_feedback_raw.csv"
CLEANED_FILE    = "quickcart_cleaned.csv"
CHECKPOINT_FILE = "enrichment_checkpoint.csv"
ENRICHED_FILE   = "quickcart_enriched.csv"
REPORT_FILE     = "quickcart_feedback_report.xlsx"

GROQ_MODEL      = "llama-3.1-8b-instant"
GROQ_DELAY      = 2.5

VALID_CATEGORIES = {"Billing", "App Bug", "Delivery", "Staff/Support", "Other"}
VALID_SENTIMENTS = {"positive", "negative", "neutral"}

client = Groq(api_key=os.getenv("GROQ_API_KEY"))


# ══════════════════════════════════════════════════════════════════════════════
# STEP 1 — CLEANING
# ══════════════════════════════════════════════════════════════════════════════

JUNK_PATTERNS = [
    r"^\.*$", r"^\?+$", r"^\s*$", r"^meh!*$",
    r"^ok i guess\s*$", r"^👍+$", r"^\t+$",
]

TIMESTAMP_FORMATS = [
    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%m/%d/%Y",
    "%d/%m/%Y", "%b %d %Y", "%B %d, %Y",
    "%B %d %Y", "%d-%b-%y", "%d-%b-%Y",
]

def is_junk(text):
    text = text.strip().lower()
    if len(text) < 5:
        return True
    for pattern in JUNK_PATTERNS:
        if re.match(pattern, text, re.IGNORECASE):
            return True
    return False

def parse_timestamp(ts):
    if pd.isna(ts) or str(ts).strip() in ["", "nan", "NaT"]:
        return "unknown"
    ts = str(ts).strip()
    for fmt in TIMESTAMP_FORMATS:
        try:
            return pd.to_datetime(ts, format=fmt).strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            continue
    try:
        return pd.to_datetime(ts, infer_datetime_format=True).strftime("%Y-%m-%d")
    except Exception:
        return "unknown"

def rating_text_flag(row):
    rating = row["rating"]
    text = str(row["feedback_text"]).lower()
    if pd.isna(rating):
        return "no_rating"
    negative_words = ["crash", "fail", "wrong", "missing", "charged", "terrible",
                      "awful", "broken", "error", "refund", "never", "worst"]
    positive_words = ["great", "love", "excellent", "amazing", "perfect", "thank"]
    has_negative = any(w in text for w in negative_words)
    has_positive = any(w in text for w in positive_words)
    if rating >= 4 and has_negative and not has_positive:
        return "possible_mismatch"
    if rating <= 2 and has_positive and not has_negative:
        return "possible_mismatch"
    return "ok"

def run_clean():
    print("\n🧹 STEP 1: Cleaning raw data...")
    df = pd.read_csv(RAW_FILE)
    original_count = len(df)
    print(f"   Raw rows loaded: {original_count}")

    df["feedback_text"] = df["feedback_text"].astype(str).str.strip()
    df = df[df["feedback_text"].notna()]
    df = df[df["feedback_text"] != ""]
    df = df[df["feedback_text"].str.lower() != "nan"]
    df = df[~df["feedback_text"].apply(is_junk)]
    df = df.drop_duplicates(subset=["feedback_text"], keep="first")
    df["timestamp"] = df["timestamp"].apply(parse_timestamp)
    df["source"] = df["source"].astype(str).str.strip().str.lower()
    df["rating_flag"] = df.apply(rating_text_flag, axis=1)

    df_clean = df[["id", "timestamp", "source", "rating", "rating_flag", "feedback_text"]]
    df_clean = df_clean.reset_index(drop=True)
    df_clean.to_csv(CLEANED_FILE, index=False)

    removed = original_count - len(df_clean)
    print(f"   ✅ Cleaned: {len(df_clean)} rows kept, {removed} removed → {CLEANED_FILE}")
    return df_clean


# ══════════════════════════════════════════════════════════════════════════════
# STEP 2 — AI ENRICHMENT
# ══════════════════════════════════════════════════════════════════════════════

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

def enrich_row(text, retries=3):
    text = str(text).strip()[:400].replace('"', "'")
    for attempt in range(retries):
        try:
            resp = client.chat.completions.create(
                model=GROQ_MODEL,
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
                print(f"   ⚠ Enrich failed: {e}")
                return "neutral", "Other", "Processing failed"

def run_enrich():
    print("\n🤖 STEP 2: AI enriching new rows...")

    cleaned = pd.read_csv(CLEANED_FILE)

    if os.path.exists(ENRICHED_FILE):
        existing = pd.read_csv(ENRICHED_FILE)
        done_ids = set(existing["id"].astype(str))
    else:
        existing = pd.DataFrame()
        done_ids = set()

    results = existing.to_dict("records") if not existing.empty else []

    if os.path.exists(CHECKPOINT_FILE):
        cp = pd.read_csv(CHECKPOINT_FILE)
        checkpoint_ids = set(cp["id"].astype(str))
        new_cp = cp[~cp["id"].astype(str).isin(done_ids)]
        results += new_cp.to_dict("records")
        done_ids |= checkpoint_ids
        print(f"   Resumed from checkpoint: {len(checkpoint_ids)} rows already done")

    to_process = cleaned[~cleaned["id"].astype(str).isin(done_ids)].reset_index(drop=True)
    total = len(to_process)

    if total == 0:
        print("   ✅ No new rows to enrich — everything is up to date")
        return pd.DataFrame(results)

    print(f"   New rows to enrich : {total}")
    print(f"   Estimated time     : ~{round(total * GROQ_DELAY / 60, 1)} minutes\n")

    for i, (_, row) in enumerate(to_process.iterrows()):
        sentiment, category, summary = enrich_row(row["feedback_text"])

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

        if (i + 1) % 10 == 0 or (i + 1) == total:
            pct = round((i + 1) / total * 100)
            print(f"   [{i+1}/{total}] {pct}% | {category} | {sentiment} — {summary[:55]}")

        if (i + 1) % 50 == 0:
            pd.DataFrame(results).to_csv(CHECKPOINT_FILE, index=False)
            print(f"   💾 Checkpoint saved ({i+1} rows)")

        time.sleep(GROQ_DELAY)

    final = pd.DataFrame(results)
    final.to_csv(ENRICHED_FILE, index=False)

    if os.path.exists(CHECKPOINT_FILE):
        os.remove(CHECKPOINT_FILE)

    print(f"\n   ✅ Enrichment done: {len(final)} total rows → {ENRICHED_FILE}")
    print(f"   Failed rows: {(final['summary'] == 'Processing failed').sum()}")
    return final


# ══════════════════════════════════════════════════════════════════════════════
# STEP 3 — REPORT GENERATION
# ══════════════════════════════════════════════════════════════════════════════

def run_report():
    print(f"\n📊 STEP 3: Regenerating Excel report...")
    try:
        import subprocess, sys
        result = subprocess.run(
            [sys.executable, "generate_report.py"],
            capture_output=True, text=True
        )
        if result.returncode == 0:
            print(f"   ✅ Report saved → {REPORT_FILE}")
        else:
            print(f"   ⚠ Report error:\n{result.stderr}")
    except Exception as e:
        print(f"   ⚠ Report generation failed: {e}")
# ══════════════════════════════════════════════════════════════════════════════
# ORCHESTRATOR
# ══════════════════════════════════════════════════════════════════════════════

def run_pipeline(reason="manual"):
    print(f"\n{'='*60}")
    print(f"🚀 PIPELINE TRIGGERED  [{reason}]")
    print(f"{'='*60}")
    start = time.time()

    try:
        run_clean()
        run_enrich()
        run_report()

        elapsed = round(time.time() - start, 1)
        print(f"\n{'='*60}")
        print(f"✅ PIPELINE COMPLETE  ({elapsed}s)")
        print(f"{'='*60}\n")

    except Exception as e:
        print(f"\n❌ PIPELINE FAILED: {e}\n")


# ══════════════════════════════════════════════════════════════════════════════
# FILE WATCHER
# ══════════════════════════════════════════════════════════════════════════════

class RawFileHandler(FileSystemEventHandler):
    def __init__(self):
        self._last_triggered = 0

    def _should_trigger(self, path):
        return os.path.basename(path) == RAW_FILE

    def on_modified(self, event):
        if not event.is_directory and self._should_trigger(event.src_path):
            now = time.time()
            if now - self._last_triggered > 3:
                self._last_triggered = now
                run_pipeline(reason=f"{RAW_FILE} modified")

    def on_created(self, event):
        if not event.is_directory and self._should_trigger(event.src_path):
            self._last_triggered = time.time()
            run_pipeline(reason=f"{RAW_FILE} created")


# ══════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("╔══════════════════════════════════════════════╗")
    print("║     QuickCart Automated Pipeline             ║")
    print("╠══════════════════════════════════════════════╣")
    print(f"║  Watching : {RAW_FILE:<33}║")
    print(f"║  Cleaned  : {CLEANED_FILE:<33}║")
    print(f"║  Enriched : {ENRICHED_FILE:<33}║")
    print(f"║  Report   : {REPORT_FILE:<33}║")
    print("╠══════════════════════════════════════════════╣")
    print("║  Drop new rows into customer_feedback_raw.csv║")
    print("║  Press Ctrl+C to stop                        ║")
    print("╚══════════════════════════════════════════════╝\n")

    observer = Observer()
    observer.schedule(RawFileHandler(), path=".", recursive=False)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n🛑 Pipeline stopped.")
        observer.stop()
    observer.join()