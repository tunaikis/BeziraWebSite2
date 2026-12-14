"""Güvenlik düzeltmelerini test eder (geçici veritabanı ve geçici fotoğraf klasörüyle):

1. Başka siteden (yabancı Origin) gelen değişiklik istekleri reddedilir
2. Yüklenen fotoğraflar yeniden oluşturulur: EXIF/GPS ve gizlenmiş veriler silinir
3. Çok büyük sayılar sunucu hatası (500) yerine düzgün bir hatayla reddedilir

Çalıştırma (proje kökünden):  python database/tests/test_security.py
"""
import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # proje kökü
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "database"))

from PIL import Image  # noqa: E402

from app import create_app  # noqa: E402
from db import get_connection  # noqa: E402
from passwords import hash_password  # noqa: E402

results = []


def check(label, ok, detail=""):
    results.append(bool(ok))
    print(f"[{'GEÇTİ' if ok else 'KALDI'}] {label}" + (f"  ->  {detail}" if detail else ""))


def db_rows(sql, params=()):
    conn = get_connection(db_path)
    try:
        return [dict(r) for r in conn.execute(sql, params)]
    finally:
        conn.close()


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
app.testing = False   # sunucu hataları test sırasında da 500 olarak dönsün
client = app.test_client()
client.post("/api/admin/login", json={"email": "admin@example.com", "password": "dogru-sifre-123"})
URL = "/api/admin/products"


def form(**overrides):
    data = {"name_tr": "Margarita", "name_en": "Margherita", "category_id": "1", "price": "250",
            "is_active": "1"}
    data.update(overrides)
    return data


def post(data, headers=None):
    return client.post(URL, data=data, content_type="multipart/form-data", headers=headers or {})


def saved_photo(response):
    return images_dir / response.json["product"]["image_path"].rsplit("/", 1)[-1]


def image_bytes(fmt, size=(20, 10), mode="RGB", **save_options):
    out = io.BytesIO()
    Image.new(mode, size, 0).save(out, format=fmt, **save_options)
    return out.getvalue()


def products():
    return db_rows("SELECT * FROM product ORDER BY id")


# ---------- 1. Başka siteden gelen istekler ----------
FOREIGN = {"Origin": "https://kotu-site.example"}
pid = post(form()).json["product"]["id"]
before = products()

cases = [
    ("Ürün ekleme", lambda h: post(form(name_tr="SAHTE"), headers=h)),
    ("Ürün düzenleme", lambda h: client.put(f"{URL}/{pid}", data=form(name_tr="SAHTE"),
                                            content_type="multipart/form-data", headers=h)),
    ("Ürün silme", lambda h: client.delete(f"{URL}/{pid}", headers=h)),
    ("Kategori ekleme", lambda h: client.post("/api/admin/categories", headers=h,
                                              json={"name_tr": "S", "name_en": "S", "is_active": True})),
    ("Kategori toplu kayıt", lambda h: client.post("/api/admin/categories/changes", headers=h,
                                                   json={"deletes": [], "updates": [], "order": [1]})),
    ("Çıkış", lambda h: client.post("/api/admin/logout", headers=h)),
]
for label, send in cases:
    r = send(FOREIGN)
    check(f"Yabancı siteden {label} -> 403", r.status_code == 403, r.status_code)
r = send({"Origin": "null"})
check("Origin 'null' (gizli çerçeve) -> 403", r.status_code == 403)
check("Yabancı isteklerden hiçbiri veritabanını değiştirmedi",
      products() == before and len(db_rows("SELECT id FROM category")) == 1)

r = client.post("/api/admin/login", json={"email": "admin@example.com", "password": "dogru-sifre-123"},
                headers=FOREIGN)
check("Yabancı siteden giriş -> 403 (giriş CSRF'i)", r.status_code == 403)

r = post(form(name_tr="Kendi sitemizden"), headers={"Origin": "http://localhost"})
check("Kendi sitemizden gelen istek kabul edilir", r.status_code == 201, r.json)
r = client.get(URL, headers=FOREIGN)
check("Okuma (GET) Origin'den etkilenmez", r.status_code == 200)

# ---------- 2. Fotoğraf temizleme ----------
# GPS konumu ve telefon modeli içeren JPEG
exif = Image.Exif()
exif[0x010F] = "TelefonMarkasi"        # Make
exif[0x0110] = "TelefonModeli-X"       # Model
exif.get_ifd(0x8825)[2] = (41.0, 0.0, 29.0)   # GPS enlem
with_gps = image_bytes("JPEG", exif=exif.tobytes())
check("(Hazırlık) Yüklenen dosyada konum/model var", b"TelefonModeli-X" in with_gps)
r = post(form(photo=(io.BytesIO(with_gps), "telefon.jpg")))
saved = saved_photo(r).read_bytes()
check("Kaydedilen fotoğrafta EXIF yok (GPS, model silindi)",
      r.status_code == 201 and b"TelefonModeli-X" not in saved and b"Exif" not in saved
      and not Image.open(io.BytesIO(saved)).getexif())

# Telefonun "yan çekildi" bilgisi (yön = 6: 90° döndür) görüntüye uygulanır
rotate = Image.Exif()
rotate[0x0112] = 6
sideways = image_bytes("JPEG", size=(40, 20), exif=rotate.tobytes())
r = post(form(photo=(io.BytesIO(sideways), "yan.jpg")))
check("Yön bilgisi silinmeden önce uygulanır (40x20 -> 20x40)",
      r.status_code == 201 and Image.open(saved_photo(r)).size == (20, 40))

# Fotoğrafın sonuna gizlenmiş HTML/kod atılır
hidden = image_bytes("PNG") + b"<html><script>alert(1)</script></html>"
r = post(form(photo=(io.BytesIO(hidden), "gizli.png")))
check("Fotoğrafın içine gizlenmiş kod kaydedilen dosyada yok",
      r.status_code == 201 and b"<script>" not in saved_photo(r).read_bytes())

for ext, fmt in (("png", "PNG"), ("webp", "WEBP")):
    r = post(form(photo=(io.BytesIO(image_bytes(fmt, mode="RGBA")), f"seffaf.{ext}")))
    check(f"Şeffaf {fmt} kaydedilir ve hâlâ {fmt}",
          r.status_code == 201 and Image.open(saved_photo(r)).format == fmt, r.json)

files_before = sorted(images_dir.glob("*"))
count_before = len(products())
bad_photos = [
    ("Sadece başlığı fotoğraf olan sahte dosya", b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "x.png"),
    ("Uzantısı ve başlığı JPEG ama içi PNG", b"\xff\xd8\xff" + image_bytes("PNG"), "x.jpg"),
    ("Çok büyük çözünürlük (8000x6000, sıkıştırma bombası)",
     image_bytes("PNG", size=(8000, 6000), mode="1"), "bomba.png"),
]
for label, data, name in bad_photos:
    r = post(form(photo=(io.BytesIO(data), name)))
    check(f"{label} -> 400", r.status_code == 400, r.json)
check("Reddedilen fotoğraflardan ne ürün ne dosya kaldı",
      len(products()) == count_before and sorted(images_dir.glob("*")) == files_before)

# ---------- 3. Çok büyük sayılar ----------
huge = "9" * 30
for label, data in [("30 haneli kategori", form(category_id=huge)),
                    ("5000 haneli kategori", form(category_id="9" * 5000)),
                    ("Kategori 0", form(category_id="0")),
                    ("5000 haneli fiyat", form(price="9" * 5000))]:
    r = post(data)
    check(f"{label} -> 400 (500 değil)", r.status_code == 400, r.status_code)
# Böyle bir adres yok: 404 ya da 405 (yöntem uymuyor) - önemli olan sunucu hatası (500) olmaması
r = client.put(f"{URL}/{huge}", data=form(), content_type="multipart/form-data")
check("Adreste dev ürün id (düzenleme) -> 404/405 (500 değil)", r.status_code in (404, 405), r.status_code)
r = client.delete(f"{URL}/{huge}")
check("Adreste dev ürün id (silme) -> 404/405 (500 değil)", r.status_code in (404, 405), r.status_code)
r = client.post("/api/admin/categories/changes",
                json={"deletes": [], "updates": [], "order": [1, 2**70]})
check("Toplu kayıtta dev kategori id -> 400", r.status_code == 400, r.status_code)
r = client.post("/api/admin/categories/changes",
                json={"deletes": [], "updates": [], "order": [1],
                      "product_orders": [{"category_id": 1, "ids": [2**64]}]})
check("Ürün sırasında dev ürün id -> 400", r.status_code == 400, r.status_code)

tmp.cleanup()
print(f"\n{sum(results)}/{len(results)} test geçti.")
sys.exit(0 if all(results) else 1)
