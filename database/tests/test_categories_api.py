"""Kategori API'sini (listeleme, ekleme, sıralama) geçici bir veritabanıyla test eder.
bezira.db'ye dokunmaz.

Çalıştırma (proje kökünden):  python database/tests/test_categories_api.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # proje kökü
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "database"))

from app import create_app  # noqa: E402
from db import get_connection  # noqa: E402
from passwords import hash_password  # noqa: E402

results = []


def check(label, ok, detail=""):
    results.append(ok)
    print(f"[{'GEÇTİ' if ok else 'KALDI'}] {label}" + (f"  ->  {detail}" if detail else ""))


def db_rows(sql, params=()):
    conn = get_connection(db_path)
    try:
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


tmp = tempfile.TemporaryDirectory()
db_path = Path(tmp.name) / "test.db"
conn = get_connection(db_path)
conn.executescript((ROOT / "database" / "schema.sql").read_text(encoding="utf-8"))
conn.execute("INSERT INTO admin (email, password_hash) VALUES (?, ?)",
             ("admin@example.com", hash_password("dogru-sifre-123")))
conn.commit()
conn.close()

app = create_app(db_path=db_path, secret_key="test-key")
client = app.test_client()
URL = "/api/admin/categories"
SAVE_URL = "/api/admin/categories/changes"

# 1. Girişsiz erişim
check("Girişsiz listeleme -> 401", client.get(URL).status_code == 401)
r = client.post(URL, json={"name_tr": "A", "name_en": "A", "is_active": True})
check("Girişsiz ekleme -> 401 ve kayıt yapılmaz",
      r.status_code == 401 and db_rows("SELECT * FROM category") == [])
check("Girişsiz toplu kayıt -> 401", client.post(SAVE_URL, json={"order": []}).status_code == 401)

client.post("/api/admin/login", json={"email": "admin@example.com", "password": "dogru-sifre-123"})

# 2. Boş liste
r = client.get(URL)
check("Giriş sonrası boş liste", r.status_code == 200 and r.json["categories"] == [])

# 3. Ekleme
r = client.post(URL, json={"name_tr": "  Pizzalar ", "name_en": "Pizzas", "is_active": True})
c1 = r.json.get("category", {})
check("Aktif kategori eklenir -> 201", r.status_code == 201)
check("Baştaki/sondaki boşluklar silinir", c1.get("name_tr") == "Pizzalar")
check("İlk kategorinin sırası 1, ürün sayısı 0", c1.get("sort_order") == 1 and c1.get("product_count") == 0)
row = db_rows("SELECT name_tr, name_en, is_active, sort_order FROM category WHERE id = ?", (c1["id"],))
check("Veritabanına doğru yazıldı (aktif = 1)",
      row == [{"name_tr": "Pizzalar", "name_en": "Pizzas", "is_active": 1, "sort_order": 1}])

r = client.post(URL, json={"name_tr": "İçecekler", "name_en": "Drinks", "is_active": False})
c2 = r.json["category"]
check("Pasif kategori eklenir (aktif = 0)",
      c2["is_active"] is False and db_rows("SELECT is_active FROM category WHERE id = ?", (c2["id"],))[0]["is_active"] == 0)
check("Yeni kategori en sona eklenir (sıra 2)", c2["sort_order"] == 2)
c3 = client.post(URL, json={"name_tr": "Tatlılar", "name_en": "Desserts", "is_active": True}).json["category"]
check("Üçüncü kategorinin sırası 3", c3["sort_order"] == 3)

# 4. Hatalı eklemeler: hiçbiri veritabanına yazılmamalı
count_before = len(db_rows("SELECT id FROM category"))
bad_requests = {
    "TR adı boş": {"name_tr": "   ", "name_en": "X", "is_active": True},
    "ENG adı eksik": {"name_tr": "X", "is_active": True},
    "Ad sayı olarak gönderilmiş": {"name_tr": 5, "name_en": "X", "is_active": True},
    "Ad 100 karakterden uzun": {"name_tr": "a" * 101, "name_en": "X", "is_active": True},
    "Aktiflik eksik": {"name_tr": "X", "name_en": "X"},
    "Aktiflik metin olarak gönderilmiş": {"name_tr": "X", "name_en": "X", "is_active": "true"},
    "Aktiflik 1 olarak gönderilmiş": {"name_tr": "X", "name_en": "X", "is_active": 1},
}
for label, body in bad_requests.items():
    r = client.post(URL, json=body)
    check(f"{label} -> 400", r.status_code == 400 and r.json["ok"] is False, r.json.get("error", ""))
r = client.post(URL, data={"name_tr": "X", "name_en": "X", "is_active": "on"})
check("Form verisiyle ekleme (CSRF) -> 400", r.status_code == 400)
r = client.post(URL, json=["liste"])
check("JSON nesne yerine liste -> 400", r.status_code == 400)
check("Hatalı isteklerin hiçbiri kaydedilmedi", len(db_rows("SELECT id FROM category")) == count_before)

r = client.post(URL, json={"name_tr": "a" * 100, "name_en": "b", "is_active": True})
check("Tam 100 karakterlik ad kabul edilir", r.status_code == 201)
c4 = r.json["category"]

# 5. Ürün sayısı: stokta olmayanlar dahil tüm ürünler sayılır
conn = get_connection(db_path)
conn.executemany(
    "INSERT INTO product (category_id, name_tr, name_en, price, is_available) VALUES (?, ?, ?, ?, ?)",
    [(c1["id"], "Margarita", "Margherita", 38000, 1),
     (c1["id"], "Sucuklu", "Sujuk", 40000, 0),
     (c2["id"], "Kola", "Cola", 5000, 1)],
)
conn.commit()
conn.close()
cats = {c["id"]: c for c in client.get(URL).json["categories"]}
check("Ürün sayısı stokta olmayanları da sayar (Pizzalar = 2)", cats[c1["id"]]["product_count"] == 2)
check("Ürünü olmayan kategori 0 gösterir", cats[c3["id"]]["product_count"] == 0)

# 6. Liste sıraya göre gelir
ids = [c["id"] for c in client.get(URL).json["categories"]]
check("Liste sıra numarasına göre gelir", ids == [c1["id"], c2["id"], c3["id"], c4["id"]])

# 7. Toplu kayıt (sağ üstteki Kaydet): yalnızca sıra
def save(deletes=(), updates=(), order=None, c=None):
    body = {"deletes": list(deletes), "updates": list(updates), "order": order}
    return (c or client).post(SAVE_URL, json=body)


def current_ids():
    return [c["id"] for c in client.get(URL).json["categories"]]


def snapshot():
    return db_rows("SELECT * FROM category ORDER BY id")


new_order = [c3["id"], c1["id"], c4["id"], c2["id"]]
r = save(order=new_order)
check("Sadece sıra değişikliği kaydedilir -> 200", r.status_code == 200, r.json.get("error", ""))
check("Yeni sıra kaydedildi", current_ids() == new_order)
check("Yanıt güncel listeyi döndürür", [c["id"] for c in r.json["categories"]] == new_order)
orders = [x["sort_order"] for x in db_rows("SELECT sort_order FROM category ORDER BY sort_order")]
check("Sıra numaraları 1'den başlayıp boşluksuz", orders == [1, 2, 3, 4])

c5 = client.post(URL, json={"name_tr": "Yeni", "name_en": "New", "is_active": True}).json["category"]
check("Sıralamadan sonra eklenen kategori yine en sona (5)", c5["sort_order"] == 5)

# 8. Toplu kayıt: düzenleme
order_now = current_ids()
r = save(updates=[{"id": c2["id"], "name_tr": " Soğuk İçecekler ", "name_en": "Cold Drinks", "is_active": True}],
         order=order_now)
check("Düzenleme kaydedilir -> 200", r.status_code == 200, r.json.get("error", ""))
row = db_rows("SELECT name_tr, name_en, is_active FROM category WHERE id = ?", (c2["id"],))[0]
check("Düzenleme veritabanına yazıldı (adlar kırpıldı, pasif -> aktif)",
      (row["name_tr"], row["name_en"], row["is_active"]) == ("Soğuk İçecekler", "Cold Drinks", 1))
check("Sadece düzenleme sırayı değiştirmez", current_ids() == order_now)

# 9. Toplu kayıt: silme + düzenleme + sıra birlikte
order_now = current_ids()
keep = [i for i in order_now if i != c3["id"]]
keep_reordered = [keep[-1]] + keep[:-1]
r = save(deletes=[c3["id"]],
         updates=[{"id": c4["id"], "name_tr": "Uzun", "name_en": "Long", "is_active": False}],
         order=keep_reordered)
check("Silme + düzenleme + sıra birlikte -> 200", r.status_code == 200, r.json.get("error", ""))
check("Silinen kategori veritabanında yok", db_rows("SELECT id FROM category WHERE id = ?", (c3["id"],)) == [])
check("Düzenleme de yazıldı",
      db_rows("SELECT name_tr, is_active FROM category WHERE id = ?", (c4["id"],))[0] == {"name_tr": "Uzun", "is_active": 0})
remaining = client.get(URL).json["categories"]
check("Yeni sıra kaydedildi", [c["id"] for c in remaining] == keep_reordered)
check("Silmeden sonra sıra numaraları boşluksuz (1, 2, 3...)",
      [c["sort_order"] for c in remaining] == list(range(1, len(remaining) + 1)))
c6 = client.post(URL, json={"name_tr": "Son", "name_en": "Last", "is_active": True}).json["category"]
check("Silmeden sonra eklenen kategori en sona gelir", c6["sort_order"] == len(remaining) + 1)

# 10. Hepsi ya da hiçbiri: bir sorun varsa HİÇBİR değişiklik yazılmaz
order_now = current_ids()
before = snapshot()
rename = {"id": c5["id"], "name_tr": "DEĞİŞMEMELİ", "name_en": "X", "is_active": False}
r = save(deletes=[c1["id"]], updates=[rename], order=[i for i in reversed(order_now) if i != c1["id"]])
check("Ürünü olan kategori silinemez -> 409", r.status_code == 409, r.json.get("error", ""))
check("...ve aynı kayıttaki düzenleme ile sıra da yazılmadı", snapshot() == before)

bad_saves = {
    "Eksik kategori (sırada yok)": (dict(order=order_now[:-1]), 409),
    "Olmayan kategori sırada": (dict(order=order_now + [9999]), 409),
    "Olmayan kategori siliniyor": (dict(deletes=[9999], order=order_now), 409),
    "Olmayan kategori düzenleniyor": (dict(updates=[{**rename, "id": 9999}], order=order_now), 409),
    "Silinen kategori sırada da var": (dict(deletes=[c6["id"]], order=order_now), 409),
    "Aynı kategori hem siliniyor hem düzenleniyor": (
        dict(deletes=[c5["id"]], updates=[rename], order=[i for i in order_now if i != c5["id"]]), 400),
    "Boş adla düzenleme": (dict(updates=[{**rename, "name_tr": "  "}], order=order_now), 400),
    "Aktiflik metin": (dict(updates=[{**rename, "is_active": "false"}], order=order_now), 400),
    "Tekrarlanan id sırada": (dict(order=order_now + [order_now[0]]), 400),
    "Metin id": (dict(order=[str(i) for i in order_now]), 400),
    "True/False id": (dict(order=[True] + order_now[1:]), 400),
    "Sıra listesi yok": (dict(order=None), 400),
}
for label, (kwargs, status) in bad_saves.items():
    r = save(**kwargs)
    check(f"Hatalı kayıt: {label} -> {status}", r.status_code == status, f"gelen {r.status_code}")
r = client.post(SAVE_URL, data="order=1")
check("Hatalı kayıt: form verisi (CSRF) -> 400", r.status_code == 400)
check("Hatalı kayıtların hiçbiri veritabanını değiştirmedi", snapshot() == before)

guest = app.test_client()
r = save(deletes=[c6["id"]], order=[i for i in order_now if i != c6["id"]], c=guest)
check("Girişsiz toplu kayıt -> 401 ve hiçbir şey değişmez", r.status_code == 401 and snapshot() == before)

# Eski ayrı düzenleme/silme/sıralama adresleri artık yok
check("Eski silme adresi yok (anında silme yapılamaz)",
      client.delete(f"{URL}/{c6['id']}").status_code == 404 and snapshot() == before)
check("Eski sıralama adresi yok", client.put(f"{URL}/order", json={"ids": order_now}).status_code == 404)

# 11. Ürün sırası (kategorinin altındaki ürünler, aynı Kaydet ile)
conn = get_connection(db_path)
conn.execute("INSERT INTO product (category_id, name_tr, name_en, price) VALUES (?, 'Karışık', 'Mixed', 45000)",
             (c1["id"],))
conn.commit()
conn.close()


def product_order(category_id):
    return [r["id"] for r in db_rows(
        "SELECT id FROM product WHERE category_id = ? ORDER BY sort_order, id", (category_id,))]


def product_snapshot():
    return db_rows("SELECT id, category_id, sort_order FROM product ORDER BY id")


pizzas = product_order(c1["id"])           # Margarita, Sucuklu, Karışık (hepsi sort_order 0)
drinks = product_order(c2["id"])
order_now = current_ids()
new_pizzas = [pizzas[2], pizzas[0], pizzas[1]]
r = client.post(SAVE_URL, json={"deletes": [], "updates": [], "order": order_now,
                                "product_orders": [{"category_id": c1["id"], "ids": new_pizzas}]})
check("Ürün sırası kaydedilir -> 200", r.status_code == 200, r.json.get("error", ""))
check("Ürünlerin yeni sırası veritabanında", product_order(c1["id"]) == new_pizzas)
check("Ürün sort_order'ları 1'den başlayıp boşluksuz",
      [r["sort_order"] for r in db_rows("SELECT sort_order FROM product WHERE category_id = ? ORDER BY sort_order",
                                        (c1["id"],))] == [1, 2, 3])
check("Başka kategorinin ürünlerine dokunulmadı",
      db_rows("SELECT sort_order FROM product WHERE category_id = ?", (c2["id"],)) == [{"sort_order": 0}])
check("Ürün sırası kategori sırasını değiştirmez", current_ids() == order_now)
r = client.get("/api/admin/products")
check("Ürün listesi yeni sırayla gelir",
      [p["id"] for p in r.json["products"] if p["category_id"] == c1["id"]] == new_pizzas)

# Kategori sırası + ürün sırası birlikte
reversed_order = list(reversed(order_now))
r = client.post(SAVE_URL, json={"deletes": [], "updates": [], "order": reversed_order,
                                "product_orders": [{"category_id": c1["id"], "ids": pizzas}]})
check("Kategori sırası ve ürün sırası birlikte kaydedilir",
      r.status_code == 200 and current_ids() == reversed_order and product_order(c1["id"]) == pizzas)

# Hatalı ürün sıraları: hiçbir şey değişmez (kategori sırası da)
before = snapshot()
products_before = product_snapshot()
order_now = current_ids()
other_order = list(reversed(order_now))
bad_product_orders = {
    "Eksik ürün": ([{"category_id": c1["id"], "ids": pizzas[:2]}], 409),
    "Fazla ürün (başka kategoriden)": ([{"category_id": c1["id"], "ids": pizzas + drinks}], 409),
    "Olmayan ürün": ([{"category_id": c1["id"], "ids": pizzas + [9999]}], 409),
    "Olmayan kategori": ([{"category_id": 9999, "ids": []}], 409),
    "Aynı kategori iki kez": ([{"category_id": c1["id"], "ids": pizzas}] * 2, 400),
    "Tekrarlanan ürün": ([{"category_id": c1["id"], "ids": pizzas + [pizzas[0]]}], 400),
    "Metin id": ([{"category_id": c1["id"], "ids": [str(i) for i in pizzas]}], 400),
    "ids yok": ([{"category_id": c1["id"]}], 400),
    "Liste değil": ({"category_id": c1["id"], "ids": pizzas}, 400),
}
for label, (product_orders, status) in bad_product_orders.items():
    r = client.post(SAVE_URL, json={"deletes": [], "updates": [], "order": other_order,
                                    "product_orders": product_orders})
    check(f"Hatalı ürün sırası: {label} -> {status}", r.status_code == status, f"gelen {r.status_code}")
check("Hatalı ürün sıralarında ne kategoriler ne ürünler değişti",
      snapshot() == before and product_snapshot() == products_before)

r = client.post(SAVE_URL, json={"deletes": [c6["id"]], "updates": [],
                                "order": [i for i in order_now if i != c6["id"]],
                                "product_orders": [{"category_id": c6["id"], "ids": []}]})
check("Silinen kategoriye ürün sırası -> 400", r.status_code == 400 and snapshot() == before)

r = guest.post(SAVE_URL, json={"deletes": [], "updates": [], "order": order_now,
                               "product_orders": [{"category_id": c1["id"], "ids": new_pizzas}]})
check("Girişsiz ürün sırası -> 401 ve değişmez", r.status_code == 401 and product_snapshot() == products_before)

# 10. Sayfa ve script
r = client.get("/admin/dashboard")
check("Dashboard'da satır şablonu ve tutamaç var",
      b'id="category-row-template"' in r.data and b'class="drag-handle"' in r.data)
check("Sıra Kaydet butonu sayfa açılınca kullanılamaz (disabled)",
      b'id="category-order-save" disabled' in r.data)
check("Kategoriler HTML'i sayfaya eklendi, include satırı görünmüyor",
      b'id="kategoriler"' in r.data and b"{%" not in r.data)
check("Ürünler bölümü ve CSS'i sayfada",
      b'id="urunler"' in r.data and b"/admin/dashboard-urunler/urunler.css" in r.data)
check("Ürün formu ve JS'i sayfada",
      b'id="product-dialog"' in r.data and b"/admin/dashboard-urunler/urunler.js" in r.data)
check("Kategori CSS ve JS'i sayfada bağlı",
      b"/admin/dashboard-kategoriler/kategoriler.css" in r.data
      and b"/admin/dashboard-kategoriler/kategoriler.js" in r.data)

tmp.cleanup()
print(f"\n{sum(results)}/{len(results)} test geçti.")
sys.exit(0 if all(results) else 1)
