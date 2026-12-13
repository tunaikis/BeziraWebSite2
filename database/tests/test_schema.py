"""Şemayı :memory: veritabanında doğrular (bezira.db'ye dokunmaz).

Çalıştırma (proje kökünden):  python database/tests/test_schema.py
"""
import sqlite3
import sys
from pathlib import Path

DATABASE_DIR = Path(__file__).resolve().parent.parent  # database/
sys.path.insert(0, str(DATABASE_DIR))

from db import get_connection  # noqa: E402

SCHEMA = (DATABASE_DIR / "schema.sql").read_text(encoding="utf-8")
results = []


def check(label, ok, detail=""):
    results.append(ok)
    print(f"[{'GEÇTİ' if ok else 'KALDI'}] {label}" + (f"  ->  {detail}" if detail else ""))


def expect_error(conn, sql, params=()):
    """SQL'in IntegrityError vermesini bekler; hata mesajını döndürür (hata yoksa None)."""
    try:
        conn.execute(sql, params)
    except sqlite3.IntegrityError as e:
        return str(e)
    return None


conn = get_connection(":memory:")
conn.executescript(SCHEMA)

POLYGON = "[[36.265, 29.410], [36.270, 29.420], [36.260, 29.425]]"
ORDER_SQL = (
    "INSERT INTO orders (order_number, customer_name, phone, latitude, longitude,"
    " zone_id, payment_method, total, kvkk_accepted) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
)

# 1. Temel ekleme
conn.execute("INSERT INTO category (name_tr, name_en) VALUES ('Pizzalar', 'Pizzas')")
conn.execute(
    "INSERT INTO product (category_id, name_tr, name_en, price) VALUES (1, 'Margarita', 'Margherita', 38000)"
)
conn.execute(
    "INSERT INTO delivery_zone (name, polygon, min_order_amount, avg_delivery_minutes)"
    " VALUES ('Kalkan Merkez', ?, 50000, 30)", (POLYGON,)
)
conn.execute(ORDER_SQL, ("BZ-0001", "Ayşe Yılmaz", "905000000000", 36.265, 29.415, 1, "cash", 76000, 1))
conn.execute(
    "INSERT INTO order_item (order_id, product_id, product_name, unit_price, quantity, line_total)"
    " VALUES (1, 1, 'Margarita', 38000, 2, 76000)"
)
order = conn.execute("SELECT order_number, status, language, created_at FROM orders WHERE id = 1").fetchone()
check("1. Kategori, ürün, bölge, sipariş ve kalem eklenebiliyor", True, dict(order))

# 2. RESTRICT: siparişi olan bölge silinemez
err = expect_error(conn, "DELETE FROM delivery_zone WHERE id = 1")
check("2. Siparişi olan bölge silinemiyor (RESTRICT)", err is not None, err)

# 3. SET NULL: ürün silinince kalemde ad ve fiyat kalır
conn.execute("DELETE FROM product WHERE id = 1")
item = conn.execute("SELECT product_id, product_name, unit_price FROM order_item WHERE id = 1").fetchone()
check(
    "3. Ürün silinince product_id NULL, ad ve fiyat duruyor (SET NULL)",
    item["product_id"] is None and item["product_name"] == "Margarita" and item["unit_price"] == 38000,
    dict(item),
)

# 4. CASCADE: sipariş silinince kalemleri de silinir
conn.execute("DELETE FROM orders WHERE id = 1")
count = conn.execute("SELECT COUNT(*) FROM order_item WHERE order_id = 1").fetchone()[0]
check("4. Sipariş silinince kalemleri de siliniyor (CASCADE)", count == 0, f"kalan kalem sayısı: {count}")

# 5. Yanlış line_total reddedilir
conn.execute(ORDER_SQL, ("BZ-0002", "John Smith", "447000000000", 36.266, 29.416, 1, "card", 38000, 1))
err = expect_error(
    conn,
    "INSERT INTO order_item (order_id, product_name, unit_price, quantity, line_total)"
    " VALUES (2, 'Margarita', 38000, 2, 50000)",
)
check("5. Yanlış line_total reddediliyor", err is not None, err)

# 6. business_settings'e ikinci satır eklenemez
conn.execute("INSERT INTO business_settings (whatsapp_number) VALUES ('905000000000')")
err = expect_error(conn, "INSERT INTO business_settings (whatsapp_number) VALUES ('905111111111')")
check("6. business_settings'e ikinci satır eklenemiyor", err is not None, err)

# 7. kvkk_accepted = 0 reddedilir
err = expect_error(conn, ORDER_SQL, ("BZ-0003", "Ali Demir", "905222222222", 36.267, 29.417, 1, "cash", 38000, 0))
check("7. kvkk_accepted = 0 olan sipariş reddediliyor", err is not None, err)

conn.close()
print(f"\nSonuç: {sum(results)}/{len(results)} test geçti.")
