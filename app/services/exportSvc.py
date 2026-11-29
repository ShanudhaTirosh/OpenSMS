"""Message CSV export, split from the screens so it can run on a worker thread (and be tested without Kivy)."""
import os

EXPORT_FILE = "opensms_export.csv"


def write_messages_csv(db, config_dir: str, limit: int = 1000):
    """Reads the newest `limit` messages and writes them to <config_dir>/opensms_export.csv. -> (path, csv_text)."""
    csv_data = db.export_messages_csv(limit=limit)
    dest = os.path.join(config_dir, EXPORT_FILE)
    with open(dest, "w", encoding="utf-8") as f:
        f.write(csv_data)
    return dest, csv_data
