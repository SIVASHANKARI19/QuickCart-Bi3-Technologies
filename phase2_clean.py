import pandas as pd
import re

# ── Load raw data ─────────────────────────────────────────────────────────────
df = pd.read_csv("customer_feedback_raw.csv")
print(f"Raw rows: {df.shape[0]}")

# ── Step 1: Drop rows with NULL or empty feedback_text ────────────────────────
df["feedback_text"] = df["feedback_text"].astype(str).str.strip()
df = df[df["feedback_text"].notna()]
df = df[df["feedback_text"] != ""]
df = df[df["feedback_text"].str.lower() != "nan"]
print(f"After dropping null/empty feedback: {df.shape[0]}")

# ── Step 2: Drop junk / meaningless feedback_text ─────────────────────────────
JUNK_PATTERNS = [
    r"^\.*$",           # only dots: ....
    r"^\?+$",           # only question marks: ?????
    r"^\s*$",           # only whitespace or tabs
    r"^meh!*$",         # meh or meh!!!!
    r"^ok i guess\s*$", # ok i guess
    r"^👍+$",           # only emoji
    r"^\t+$",           # only tabs
]

def is_junk(text):
    text = text.strip().lower()
    if len(text) < 5:
        return True
    for pattern in JUNK_PATTERNS:
        if re.match(pattern, text, re.IGNORECASE):
            return True
    return False

before = df.shape[0]
df = df[~df["feedback_text"].apply(is_junk)]
print(f"After dropping junk feedback: {df.shape[0]} (removed {before - df.shape[0]})")

# ── Step 3: Deduplicate on feedback_text ──────────────────────────────────────
before = df.shape[0]
df = df.drop_duplicates(subset=["feedback_text"], keep="first")
print(f"After deduplication on feedback_text: {df.shape[0]} (removed {before - df.shape[0]})")

# ── Step 4: Standardize timestamps ───────────────────────────────────────────
TIMESTAMP_FORMATS = [
    "%Y-%m-%d %H:%M:%S",   # 2024-01-11 19:14:46
    "%Y-%m-%d",             # 2024-03-19
    "%m/%d/%Y",             # 03/20/2024
    "%d/%m/%Y",             # 17/03/2024
    "%b %d %Y",             # Mar 6 2024
    "%B %d, %Y",            # March 23, 2024
    "%B %d %Y",             # January 5 2024
    "%d-%b-%y",             # 09-Mar-24
    "%d-%b-%Y",             # 09-Mar-2024
]

def parse_timestamp(ts):
    if pd.isna(ts) or str(ts).strip() in ["", "nan", "NaT"]:
        return "unknown"
    ts = str(ts).strip()
    for fmt in TIMESTAMP_FORMATS:
        try:
            return pd.to_datetime(ts, format=fmt).strftime("%Y-%m-%d")
        except (ValueError, TypeError):
            continue
    # fallback: let pandas try
    try:
        return pd.to_datetime(ts, infer_datetime_format=True).strftime("%Y-%m-%d")
    except Exception:
        return "unknown"

df["timestamp_clean"] = df["timestamp"].apply(parse_timestamp)

# Report timestamp parsing results
unknown_ts = (df["timestamp_clean"] == "unknown").sum()
print(f"\nTimestamp parsing:")
print(f"  Successfully parsed : {df.shape[0] - unknown_ts}")
print(f"  Could not parse     : {unknown_ts}")
print(f"  Sample parsed values: {df['timestamp_clean'].dropna().head(5).tolist()}")

# ── Step 5: Normalize source column ──────────────────────────────────────────
df["source"] = df["source"].astype(str).str.strip().str.lower()
print(f"\nSource value counts:\n{df['source'].value_counts()}")

# ── Step 6: Flag rating vs text mismatch (keep rating, add warning flag) ─────
def rating_text_flag(row):
    """Flag rows where rating seems inconsistent — for reference only."""
    rating = row["rating"]
    text = str(row["feedback_text"]).lower()
    if pd.isna(rating):
        return "no_rating"
    # High rating but text looks negative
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

df["rating_flag"] = df.apply(rating_text_flag, axis=1)
mismatches = (df["rating_flag"] == "possible_mismatch").sum()
print(f"\nRating vs text mismatches flagged: {mismatches}")

# ── Step 7: Build final clean dataframe ──────────────────────────────────────
df_clean = df[[
    "id",
    "timestamp_clean",
    "source",
    "rating",
    "rating_flag",
    "feedback_text"
]].rename(columns={"timestamp_clean": "timestamp"})

df_clean = df_clean.reset_index(drop=True)

# ── Step 8: Save cleaned file ─────────────────────────────────────────────────
df_clean.to_csv("quickcart_cleaned.csv", index=False)
print(f"\n✅ Cleaned file saved: quickcart_cleaned.csv")
print(f"   Final row count: {df_clean.shape[0]}")

# ── Step 9: Final summary ─────────────────────────────────────────────────────
print("\n" + "=" * 60)
print("CLEANING SUMMARY")
print("=" * 60)
print(f"Original rows         : 1810")
print(f"Final clean rows      : {df_clean.shape[0]}")
print(f"Rows removed          : {1810 - df_clean.shape[0]}")
print(f"\nTimestamp 'unknown'   : {(df_clean['timestamp'] == 'unknown').sum()}")
print(f"Missing ratings       : {df_clean['rating'].isna().sum()}")
print(f"Rating mismatches     : {mismatches}")
print(f"\nSource breakdown:")
print(df_clean["source"].value_counts().to_string())
print("\nSample clean rows:")
print(df_clean.head(3).to_string())