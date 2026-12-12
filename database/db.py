"""Veritabanı bağlantısı."""
import sqlite3
from pathlib import Path

# Proje kökü: bu dosyanın (database/db.py) bir üst klasörü
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "bezira.db"


def get_connection(db_path=DB_PATH):
    """bezira.db'ye bağlanır ve gerekli ayarları uygular.

    db_path yalnızca testlerde ":memory:" vermek için var; normalde boş bırakılır.
    """
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row             # sonuçlara row["name_tr"] gibi erişim
    conn.execute("PRAGMA foreign_keys = ON;")  # FK kuralları SQLite'ta varsayılan olarak kapalı
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn
