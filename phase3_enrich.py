import pandas as pd
import os
import json
import time
from dotenv import load_dotenv
from google import genai

load_dotenv()

# ── Setup ─────────────────────────────────────────────────────────────────────
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
VALID_CATEGORIES = {"Billing", "App Bug", "Delivery", "Staff/Support", "Other"}
VALID_SENTIMENTS = {"positive", "negative", "neutral"}

# ── Load cleaned data ─────────────────────────────────────────────────────────
df = pd.read_csv("quickcart_cleaned.csv")
print(f"Loaded {len(df)} rows to enrich")

# ── Load checkpoint if exists (so we can resume if crashed) ───────────────────
CHECKPOINT_FILE = "enrichment_checkpoint.csv"
if os.path.exists(CHECKPOINT_FILE):
    done_df = pd.read_csv(CHECKPOINT_FILE)
    done_ids = set(done_df["id"].tolist())
    print(f"Resuming — {len(done_ids)} rows already done")
else:
    done_df = pd.DataFrame()
    done_ids = set()

# ── Prompt builder ────────────────────────────────────────────────────────────
def build_prompt(text):
    return f"""You are analyzing customer feedback for QuickCart, a food and grocery delivery app.

Analyze this feedback and return ONLY a JSON object with exactly these three fields:
- "sentiment": must be exactly one of: positive, negative, neutral
- "category": must be exactly one of: Billing, App Bug, Delivery, Staff/Support, Other
- "summary": a single plain English sentence (max 15 words) describing the core issue or praise

Category definitions:
- Billing: payment issues, wrong charges, refunds, coupons, fees
- App Bug: crashes, errors, UI problems, login issues, technical glitches
- Delivery: late/missing orders, wrong items, delivery person issues
- Staff/Support: customer service agents, support experience, staff behavior
- Other: anything that does not clearly fit above

Rules:
- Return ONLY the JSON object, no extra text, no markdown, no backticks
- Even if the text is sarcastic, detect the TRUE sentiment from meaning
- Never invent a category outside the fixed list

Feedback: "{text}"

JSON:"""

# ── Parse and validate AI response ───────────────────────────────────────────
def parse_response(raw_text):
    try:
        # Strip any accidental markdown
        clean = raw_text.strip().strip("```json").strip("```").strip()
        data = json.loads(clean)

        sentiment = data.get("sentiment", "").strip().lower()
        category = data.get("category", "").strip()
        summary = data.get("summary", "").strip()

        # Validate fields
        if sentiment not in VALID_SENTIMENTS:
            sentiment = "neutral"
        if category not in VALID_CATEGORIES:
            category = "Other"
        if not summary or len(summary) < 3:
            summary = "No summary available"

        return sentiment, category, summary
    except Exception:
        return "neutral", "Other", "Could not parse response"

# ── Enrich one row with retry logic ──────────────────────────────────────────
def enrich_row(text, retries=3):
    for attempt in range(retries):
        try:
            response = client.models.generate_content(
                model="gemini-2.0-flash",
                contents=build_prompt(text)
            )
            return parse_response(response.text)
        except Exception as e:
            print(f"    Attempt {attempt+1} failed: {e}")
            time.sleep(5 * (attempt + 1))
    return "neutral", "Other", "Enrichment failed after retries"

# ── Main enrichment loop ──────────────────────────────────────────────────────
results = []
to_process = df[~df["id"].isin(done_ids)]
total = len(to_process)
print(f"Rows to process: {total}\n")

for i, (_, row) in enumerate(to_process.iterrows()):
    text = str(row["feedback_text"]).strip()
    sentiment, category, summary = enrich_row(text)

    results.append({
        "id": row["id"],
        "timestamp": row["timestamp"],
        "source": row["source"],
        "rating": row["rating"],
        "rating_flag": row["rating_flag"],
        "feedback_text": row["feedback_text"],
        "sentiment": sentiment,
        "category": category,
        "summary": summary
    })

    # Progress every 10 rows
    if (i + 1) % 10 == 0:
        print(f"  [{i+1}/{total}] Last: {category} | {sentiment} | {summary[:50]}")

    # Save checkpoint every 50 rows
    if (i + 1) % 50 == 0:
        checkpoint = pd.DataFrame(results)
        if not done_df.empty:
            checkpoint = pd.concat([done_df, checkpoint], ignore_index=True)
        checkpoint.to_csv(CHECKPOINT_FILE, index=False)
        print(f"  ✅ Checkpoint saved at row {i+1}")

    # Rate limit — 15 requests/min free tier = 4 sec gap
    time.sleep(4)

# ── Combine with any previous checkpoint data ─────────────────────────────────
final_df = pd.DataFrame(results)
if not done_df.empty:
    final_df = pd.concat([done_df, final_df], ignore_index=True)

# ── Save final enriched file ──────────────────────────────────────────────────
final_df.to_csv("quickcart_enriched.csv", index=False)
print(f"\n✅ Enrichment complete!")
print(f"   Total rows enriched: {len(final_df)}")
print(f"\nCategory breakdown:")
print(final_df["category"].value_counts().to_string())
print(f"\nSentiment breakdown:")
print(final_df["sentiment"].value_counts().to_string())
print(f"\nSample output:")
print(final_df[["feedback_text","sentiment","category","summary"]].head(5).to_string())