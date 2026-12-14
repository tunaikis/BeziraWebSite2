"""Ürün ekleme API'sini geçici bir veritabanı ve geçici fotoğraf klasörüyle test eder.
bezira.db'ye ve images/products klasörüne dokunmaz.

Çalıştırma (proje kökünden):  python database/tests/test_products_api.py
"""
import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # proje kökü
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "database"))

from PIL import Image  # noqa: E402

from app import MAX_PHOTO_BYTES, create_app  # noqa: E402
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


def photo_files():
    return sorted(p.name for p in images_dir.glob("*")) if images_dir.exists() else []


tmp = tempfile.TemporaryDirectory()
db_path = Path(tmp.name) / "test.db"
images_dir = Path(tmp.name) / "products"
conn = get_connection(db_path)
conn.executescript((ROOT / "database" / "schema.sql").read_text(encoding="utf-8"))
conn.execute("INSERT INTO admin (email, password_hash) VALUES (?, ?)",
             ("admin@example.com", hash_password("dogru-sifre-123")))
conn.execute("INSERT INTO category (id, name_tr, name_en, sort_order) VALUES (1, 'Pizzalar', 'Pizzas', 1)")
conn.commit()
conn.close()

app = create_app(db_path=db_path, secret_key="test-key", product_images_dir=images_dir)
client = app.test_client()
URL = "/api/admin/products"

def make_image(fmt, size=(20, 10), exif=None):
    """Pillow ile gerçek, küçük bir fotoğraf üretir."""
    out = io.BytesIO()
    options = {"exif": exif} if exif is not None else {}
    Image.new("RGB", size, (200, 30, 30)).save(out, format=fmt, **options)
    return out.getvalue()


PNG = make_image("PNG")
JPG = make_image("JPEG")
WEBP = make_image("WEBP")


def form(**overrides):
    data = {"name_tr": "Margarita", "name_en": "Margherita", "category_id": "1", "price": "250",
            "description_tr": "Domates, mozzarella", "description_en": "Tomato, mozzarella", "is_active": "1"}
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


def post(data, c=None):
    return (c or client).post(URL, data=data, content_type="multipart/form-data")


# 1. Girişsiz erişim
guest = app.test_client()
r = post(form(), c=guest)
check("Girişsiz ekleme -> 401 ve kayıt yapılmaz", r.status_code == 401 and db_rows("SELECT * FROM product") == [])

client.post("/api/admin/login", json={"email": "admin@example.com", "password": "dogru-sifre-123"})

# 2. Fotoğrafsız ekleme
r = post(form())
rows = db_rows("SELECT * FROM product")
check("Fotoğrafsız ekleme -> 201", r.status_code == 201, r.json)
check("Tüm alanlar veritabanına doğru yazıldı",
      len(rows) == 1 and rows[0]["name_tr"] == "Margarita" and rows[0]["name_en"] == "Margherita"
      and rows[0]["category_id"] == 1 and rows[0]["price"] == 250
      and rows[0]["description_tr"] == "Domates, mozzarella" and rows[0]["description_en"] == "Tomato, mozzarella"
      and rows[0]["is_available"] == 1 and rows[0]["image_path"] is None, rows)
check("sort_order boş bırakıldı (varsayılan 0)", rows[0]["sort_order"] == 0)
check("Cevapta kaydedilen ürün var", r.json["product"]["id"] == rows[0]["id"] and r.json["product"]["is_active"] is True)

# 3. Boşluklar kırpılır, pasif ürün, boş açıklama
r = post(form(name_tr="  Ayran  ", name_en=" Ayran ", price=" 0 ", description_tr="", description_en=None,
              is_active="0"))
row = db_rows("SELECT * FROM product WHERE id = ?", (r.json["product"]["id"],))[0] if r.status_code == 201 else {}
check("Pasif, 0 fiyatlı, açıklamasız ürün eklenir; boşluklar kırpılır",
      r.status_code == 201 and row["name_tr"] == "Ayran" and row["name_en"] == "Ayran" and row["price"] == 0
      and row["is_available"] == 0 and row["description_tr"] == "" and row["description_en"] == "", r.json)

# 4. Fotoğraflı ekleme (PNG, JPG, WEBP)
for ext, content in (("png", PNG), ("jpg", JPG), ("webp", WEBP)):
    r = post(form(photo=(io.BytesIO(content), f"foto.{ext}")))
    path = r.json.get("product", {}).get("image_path") or ""
    saved = images_dir / path.rsplit("/", 1)[-1] if path else None
    check(f"{ext.upper()} fotoğraf kaydedilir ve yolu veritabanına yazılır",
          r.status_code == 201 and path.startswith("/images/products/") and path.endswith(f".{ext}")
          and saved.exists() and Image.open(saved).format == {"png": "PNG", "jpg": "JPEG", "webp": "WEBP"}[ext],
          r.json)

# Kullanıcının dosya adı kullanılmaz, uzantı içerikten belirlenir
r = post(form(photo=(io.BytesIO(PNG), "../../app.py")))
path = r.json["product"]["image_path"]
check("Dosya adı rastgele, uzantı içerikten (../../app.py adlı PNG -> .png)",
      r.status_code == 201 and path.endswith(".png") and "app" not in path)

# 5. Geçersiz istekler: hiçbir şey kaydedilmez, fotoğraf da kalmaz
count_before = len(db_rows("SELECT * FROM product"))
files_before = photo_files()
bad_cases = [
    ("Adı TR boş", form(name_tr="")),
    ("Adı TR sadece boşluk", form(name_tr="   ")),
    ("Adı ENG yok", form(name_en=None)),
    ("Ad 100 karakterden uzun", form(name_tr="a" * 101)),
    ("Açıklama 500 karakterden uzun", form(description_en="a" * 501)),
    ("Kategori seçilmemiş", form(category_id="")),
    ("Kategori sayı değil", form(category_id="abc")),
    ("Fiyat boş", form(price="")),
    ("Fiyat eksi", form(price="-5")),
    ("Fiyat ondalık", form(price="12.5")),
    ("Fiyat çok büyük", form(price="1000001")),
    ("Aktiflik geçersiz", form(is_active="evet")),
    ("Fotoğraf değil (metin dosyası .png adıyla)", form(photo=(io.BytesIO(b"merhaba"), "foto.png"))),
    ("Fotoğraf değil (HTML)", form(photo=(io.BytesIO(b"<script>alert(1)</script>"), "x.jpg"))),
]
for label, data in bad_cases:
    r = post(data)
    check(f"{label} -> 400", r.status_code == 400 and r.json["ok"] is False, r.json)
check("Geçersiz isteklerde ürün eklenmedi", len(db_rows("SELECT * FROM product")) == count_before)

# Kategori yok
r = post(form(category_id="999", photo=(io.BytesIO(PNG), "foto.png")))
check("Olmayan kategori -> 409", r.status_code == 409, r.json)
check("Olmayan kategoride ürün de fotoğraf da kalmadı",
      len(db_rows("SELECT * FROM product")) == count_before and photo_files() == files_before)

# 5 MB'tan büyük fotoğraf
big = b"\x89PNG\r\n\x1a\n" + b"\x00" * MAX_PHOTO_BYTES
r = post(form(photo=(io.BytesIO(big), "buyuk.png")))
check("5 MB'tan büyük fotoğraf reddedilir (JSON hata)", r.status_code in (400, 413) and r.json["ok"] is False,
      r.status_code)
check("Büyük fotoğrafta ürün de dosya da kalmadı",
      len(db_rows("SELECT * FROM product")) == count_before and photo_files() == files_before)

# 6. Listeleme
check("Girişsiz listeleme -> 401", guest.get(URL).status_code == 401)

conn = get_connection(db_path)
conn.execute("INSERT INTO category (id, name_tr, name_en, sort_order) VALUES (2, 'İçecekler', 'Drinks', 0)")
conn.execute("INSERT INTO product (category_id, name_tr, name_en, price) VALUES (2, 'Kola', 'Cola', 60)")
conn.commit()
conn.close()

r = client.get(URL)
products = r.json["products"]
check("Listeleme -> tüm ürünler", r.status_code == 200 and len(products) == len(db_rows("SELECT * FROM product")))
check("Kategori adı da geliyor", products[0]["category_name"] == "İçecekler" and products[1]["category_name"] == "Pizzalar")
check("Sıra: önce kategorinin sırası (İçecekler 0, Pizzalar 1), sonra eklenme",
      products[0]["name_tr"] == "Kola" and [p["id"] for p in products[1:]] == sorted(p["id"] for p in products[1:]))
first_pizza = products[1]
check("Ürün alanları eksiksiz", first_pizza["name_en"] == "Margherita" and first_pizza["price"] == 250
      and first_pizza["description_tr"] == "Domates, mozzarella" and first_pizza["is_active"] is True
      and first_pizza["image_path"] is None)

# 7. Düzenleme
def put(product_id, data, c=None):
    return (c or client).put(f"{URL}/{product_id}", data=data, content_type="multipart/form-data")


def product(product_id):
    return db_rows("SELECT * FROM product WHERE id = ?", (product_id,))[0]


def photo_file(image_path):
    return images_dir / image_path.rsplit("/", 1)[-1]


r = post(form(photo=(io.BytesIO(PNG), "ilk.png")))
pid = r.json["product"]["id"]
first_photo = product(pid)["image_path"]

check("Girişsiz düzenleme -> 401 ve değişmez",
      put(pid, form(name_tr="X"), c=guest).status_code == 401 and product(pid)["name_tr"] == "Margarita")

r = put(pid, form(name_tr=" Karışık ", name_en="Mixed", category_id="2", price="300", description_tr="",
                  description_en="New", is_active="0"))
row = product(pid)
check("Düzenleme -> tüm alanlar güncellenir", r.status_code == 200 and row["name_tr"] == "Karışık"
      and row["name_en"] == "Mixed" and row["category_id"] == 2 and row["price"] == 300
      and row["description_tr"] == "" and row["description_en"] == "New" and row["is_available"] == 0, r.json)
check("Fotoğraf gönderilmezse eski fotoğraf kalır",
      row["image_path"] == first_photo and photo_file(first_photo).exists())
check("Düzenleme sort_order'a dokunmaz", row["sort_order"] == 0)

r = put(pid, form(photo=(io.BytesIO(JPG), "yeni.jpg")))
row = product(pid)
check("Yeni fotoğraf eskisinin yerine geçer, eski dosya silinir",
      r.status_code == 200 and row["image_path"] != first_photo and row["image_path"].endswith(".jpg")
      and photo_file(row["image_path"]).exists() and not photo_file(first_photo).exists())
second_photo = row["image_path"]

r = put(pid, form(remove_photo="1"))
row = product(pid)
check("remove_photo=1 -> fotoğraf kaldırılır, dosya silinir",
      r.status_code == 200 and row["image_path"] is None and not photo_file(second_photo).exists())

before = product(pid)
files_before = photo_files()
for label, data in [("Ad boş", form(name_tr=" ")), ("Fiyat ondalık", form(price="1.5")),
                    ("Fotoğraf değil", form(photo=(io.BytesIO(b"merhaba"), "x.png")))]:
    r = put(pid, data)
    check(f"Düzenlemede {label} -> 400", r.status_code == 400, r.json)
r = put(pid, form(category_id="999", photo=(io.BytesIO(PNG), "x.png")))
check("Düzenlemede olmayan kategori -> 409", r.status_code == 409, r.json)
check("Hatalı düzenlemelerde ürün ve fotoğraflar değişmedi",
      product(pid) == before and photo_files() == files_before)
check("Olmayan ürünü düzenleme -> 404", put(99999, form()).status_code == 404)

# 8. Silme
r = put(pid, form(photo=(io.BytesIO(WEBP), "son.webp")))
last_photo = product(pid)["image_path"]
check("Girişsiz silme -> 401 ve silinmez",
      guest.delete(f"{URL}/{pid}").status_code == 401
      and len(db_rows("SELECT id FROM product WHERE id = ?", (pid,))) == 1)

# Siparişte geçen ürün silinince sipariş kalemi kalır (ad/fiyat kopyası), product_id NULL olur
conn = get_connection(db_path)
conn.execute("INSERT INTO delivery_zone (id, name, polygon, min_order_amount, avg_delivery_minutes) "
             "VALUES (1, 'Merkez', '[]', 0, 30)")
conn.execute("INSERT INTO orders (id, order_number, customer_name, phone, latitude, longitude, zone_id, "
             "payment_method, total, kvkk_accepted) VALUES (1, 'B1', 'Ali', '555', 41, 29, 1, 'cash', 300, 1)")
conn.execute("INSERT INTO order_item (order_id, product_id, product_name, unit_price, quantity, line_total) "
             "VALUES (1, ?, 'Karışık', 300, 1, 300)", (pid,))
conn.commit()
conn.close()

r = client.delete(f"{URL}/{pid}")
check("Silme -> 200, ürün veritabanından kalkar",
      r.status_code == 200 and db_rows("SELECT id FROM product WHERE id = ?", (pid,)) == [], r.json)
check("Silinen ürünün fotoğrafı da silinir", not photo_file(last_photo).exists())
items = db_rows("SELECT * FROM order_item")
check("Geçmiş sipariş kalemi durur, product_id NULL olur",
      len(items) == 1 and items[0]["product_id"] is None and items[0]["product_name"] == "Karışık")
check("Olmayan ürünü silme -> 404", client.delete(f"{URL}/{pid}").status_code == 404)

# Veritabanında başka yeri gösteren bir adres varsa o dosya silinmez
outside = Path(tmp.name) / "dokunma.txt"
outside.write_text("x")
conn = get_connection(db_path)
cur = conn.execute("INSERT INTO product (category_id, name_tr, name_en, price, image_path) "
                   "VALUES (1, 'A', 'A', 1, '/images/products/../dokunma.txt')")
conn.commit()
conn.close()
r = client.delete(f"{URL}/{cur.lastrowid}")
check("Klasör dışını gösteren fotoğraf adresi silinmez (../)", r.status_code == 200 and outside.exists())

# 9. Sayfa
r = client.get("/admin/dashboard")
check("Ürün formunda Kaydet butonu ve fotoğraf alanı var",
      b'id="product-form-save"' in r.data and b'id="product-photo"' in r.data)
check("Ürünlerde sağ üstteki Kaydet yok", b'id="product-save"' not in r.data)
check("Satırlarda \"...\" menüsü (Düzenle / Sil) var", b'id="product-row-menu"' in r.data)

tmp.cleanup()
print(f"\n{sum(results)}/{len(results)} test geçti.")
sys.exit(0 if all(results) else 1)
