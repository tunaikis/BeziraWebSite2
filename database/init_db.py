"""schema.sql'i çalıştırıp bezira.db dosyasını oluşturur.

Çalıştırma (proje kökünden):  python database/init_db.py
Defalarca çalıştırılabilir; IF NOT EXISTS sayesinde var olan tablolara dokunmaz.
Örnek veri eklemez.
"""
from pathlib import Path

from db import DB_PATH, get_connection

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"


def main():
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = get_connection()
    try:
        conn.executescript(schema)
        tables = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    finally:
        conn.close()

    print(f"Veritabanı hazır: {DB_PATH}")
    print("Tablolar:")
    for row in tables:
        print(f"  - {row['name']}")


if __name__ == "__main__":
    main()
