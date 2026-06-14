import pandas as pd

new_rows = [
    {
        "id": 1811,
        "timestamp": "2024-06-01",
        "source": "app_store_review",
        "rating": 1.0,
        "feedback_text": "App keeps crashing every time I try to checkout"
    },
    {
        "id": 1812,
        "timestamp": "2024-06-02",
        "source": "google_play",
        "rating": 5.0,
        "feedback_text": "Delivery was super fast, loved the experience!"
    }
]

new_df = pd.DataFrame(new_rows)
new_df.to_csv("customer_feedback_raw.csv", mode="a", header=False, index=False)
print(f"✅ {len(new_rows)} rows added")