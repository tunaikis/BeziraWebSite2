"""Bezira web sunucusu (Flask).

Çalıştırma (proje kökünden):  python app.py
Sonra tarayıcıda:              http://127.0.0.1:5000/admin/

Yalnızca açıkça listelenen dosyalar sunulur; bezira.db, .py dosyaları gibi
proje kökündeki diğer dosyalara tarayıcıdan erişilemez.
"""
import os
import secrets
import sqlite3
import sys
import time
import warnings
from datetime import timedelta
from functools import wraps
from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit

from flask import (Flask, abort, jsonify, make_response, redirect, render_template, request,
                   send_from_directory, session)

from PIL import Image, ImageOps, UnidentifiedImageError

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "database"))

from db import DB_PATH, get_connection  # noqa: E402
from passwords import DUMMY_HASH, verify_password  # noqa: E402

# --- Brute-force koruması: aynı IP'den çok fazla hatalı denemeyi geçici engelle ---
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60

MAX_CATEGORY_NAME_LENGTH = 100  # formdaki maxlength ile aynı

# Ürünler (sınırlar ürün formundaki maxlength'lerle aynı)
MAX_PRODUCT_NAME_LENGTH = 100
MAX_PRODUCT_DESCRIPTION_LENGTH = 500
MAX_PRODUCT_PRICE = 1_000_000          # TL, tam sayı; yazım hatalarına karşı üst sınır
MAX_PHOTO_BYTES = 5 * 1024 * 1024      # 5 MB
PRODUCT_IMAGES_DIR = ROOT / "images" / "products"   # yüklenen ürün fotoğrafları
MAX_PHOTO_PIXELS = 40_000_000          # ~40 megapiksel; daha büyüğü "sıkıştırma bombası" sayılır

# Veritabanındaki id'ler en fazla bu kadar olabilir (SQLite INTEGER sınırı).
# Daha büyük sayılar sunucu hatasına yol açmasın diye baştan reddedilir.
MAX_DB_ID = 2**63 - 1

# admin klasöründen giriş yapmadan sunulabilecek dosyalar (izin listesi)
PUBLIC_ADMIN_FILES = {
    "admin.css", "admin-login.js", "dashboard.css", "dashboard.js",
    "dashboard-kategoriler/kategoriler.css", "dashboard-kategoriler/kategoriler.js",
    "dashboard-urunler/urunler.css", "dashboard-urunler/urunler.js",
}


def _load_secret_key():
    """Oturum çerezlerini imzalayan gizli anahtar.

    Önce BEZIRA_SECRET_KEY ortam değişkenine bakar; yoksa .secret_key dosyasını
    kullanır, o da yoksa oluşturur (dosya .gitignore'da, repoya girmez).
    """
    key = os.environ.get("BEZIRA_SECRET_KEY")
    if key:
        return key
    key_file = ROOT / ".secret_key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()


def detect_image_type(data):
    """Dosyanın ilk baytlarına bakarak gerçekten fotoğraf mı anlar.

    Dosya adına ya da tarayıcının söylediği türe güvenilmez (kolayca değiştirilebilir).
    JPEG / PNG / WEBP ise uzantıyı, değilse None döner.
    """
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def parse_id(text):
    """Formdan gelen id metnini sayıya çevirir. Geçersizse ya da sınır dışıysa None."""
    if not text.isascii() or not text.isdecimal() or len(text) > 19:
        return None
    value = int(text)
    return value if 1 <= value <= MAX_DB_ID else None


# Pillow bu sınırın üstündeki çözünürlükte uyarı verir (clean_photo bunu hata sayar)
Image.MAX_IMAGE_PIXELS = MAX_PHOTO_PIXELS

# Fotoğraf türü -> Pillow'un kayıt biçimi
PHOTO_FORMATS = {"jpg": "JPEG", "png": "PNG", "webp": "WEBP"}


def clean_photo(data, ext):
    """Fotoğrafı açıp yeniden oluşturur: içindeki EXIF (GPS konumu, tarih, telefon modeli),
    yorumlar ve fotoğrafın içine gizlenmiş başka veriler atılır; yalnızca görüntü kalır.

    Telefonun "yan çekildi" bilgisi (EXIF yönü) silinmeden önce görüntüye uygulanır,
    yoksa fotoğraf yan görünür. Temizlenmiş dosyanın baytlarını döner; açılamazsa None.
    """
    try:
        with warnings.catch_warnings():
            # Çok büyük çözünürlük (sıkıştırma bombası) uyarısı hata sayılır
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format != PHOTO_FORMATS[ext]:
                    return None   # içerik başka bir biçim
                image.load()
                image = ImageOps.exif_transpose(image)
                if ext == "jpg" and image.mode not in ("RGB", "L"):
                    image = image.convert("RGB")
                elif ext == "webp" and image.mode not in ("RGB", "RGBA"):
                    image = image.convert("RGBA")
                out = BytesIO()
                options = {"jpg": {"quality": 88, "optimize": True},
                           "png": {"optimize": True},
                           "webp": {"quality": 88}}[ext]
                # Renk profili gizli bilgi içermez, renkler doğru görünsün diye korunur
                icc_profile = image.info.get("icc_profile")
                if icc_profile:
                    options["icc_profile"] = icc_profile
                image.save(out, format=PHOTO_FORMATS[ext], **options)
                return out.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning,
            OSError, ValueError, SyntaxError):
        return None


def create_app(db_path=DB_PATH, secret_key=None, product_images_dir=PRODUCT_IMAGES_DIR):
    # template_folder: dashboard.html, bölümlerin HTML'ini {% include %} ile buradan alır
    app = Flask(__name__, static_folder=None, template_folder=str(ROOT / "admin"))
    app.config.update(
        DB_PATH=db_path,
        SECRET_KEY=secret_key or _load_secret_key(),
        SESSION_COOKIE_HTTPONLY=True,        # JavaScript çerezi okuyamaz
        SESSION_COOKIE_SAMESITE="Lax",       # başka sitelerden gelen POST'larda çerez gönderilmez
        # Site HTTPS'te yayına alınınca BEZIRA_HTTPS=1 verilmeli
        SESSION_COOKIE_SECURE=os.environ.get("BEZIRA_HTTPS") == "1",
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
        # Bir isteğin en büyük boyutu: fotoğraf + form alanları için biraz pay
        MAX_CONTENT_LENGTH=MAX_PHOTO_BYTES + 64 * 1024,
        PRODUCT_IMAGES_DIR=Path(product_images_dir),
    )
    failed_attempts = {}  # ip -> (deneme sayısı, ilk hatalı deneme zamanı)

    @app.before_request
    def reject_cross_site_writes():
        """Başka bir siteden gönderilmiş değişiklik isteklerini reddeder (CSRF'e karşı 2. katman).

        Tarayıcılar POST / PUT / DELETE isteklerine, isteğin hangi siteden geldiğini (Origin)
        ekler ve sayfa bunu değiştiremez. Bizim siteden gelmiyorsa istek işlenmez.
        Origin hiç yoksa (tarayıcı dışı araçlar) istek geçer: oturum çerezi zaten
        yalnızca tarayıcıdadır ve ilk katman (SameSite çerezi) yerinde durur.
        """
        if request.method in ("GET", "HEAD", "OPTIONS") or not request.path.startswith("/api/"):
            return None
        origin = request.headers.get("Origin")
        if origin is None:
            return None
        if origin == "null" or urlsplit(origin).netloc != request.host:
            return jsonify(ok=False, error="İstek başka bir siteden geldiği için reddedildi."), 403
        return None

    @app.after_request
    def security_headers(response):
        # Sayfalar başka sitelerin içine (iframe) gömülemesin: clickjacking koruması.
        # X-Frame-Options eski tarayıcılar, frame-ancestors yenileri için.
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        # Tarayıcı dosya türünü tahmin etmesin (ör. bir dosyayı script sanıp çalıştırmasın)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    def login_required(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if "admin_id" not in session:
                return redirect("/admin/")
            return view(*args, **kwargs)
        return wrapper

    # --- Sayfalar ---
    @app.get("/")
    def home():
        return send_from_directory(ROOT, "index.html")

    @app.get("/admin/")
    def admin_login_page():
        if "admin_id" in session:
            return redirect("/admin/dashboard")
        return send_from_directory(ROOT / "admin", "index.html")

    @app.get("/admin")
    def admin_no_slash():
        return redirect("/admin/")

    @app.get("/admin/dashboard")
    @login_required
    def admin_dashboard():
        # Bölümlerin HTML'i (ör. dashboard-kategoriler/kategoriler.html) sayfaya burada eklenir
        response = make_response(render_template("dashboard.html"))
        response.headers["Cache-Control"] = "no-store"  # çıkıştan sonra "geri" ile görünmesin
        return response

    @app.get("/admin/<path:filename>")
    def admin_assets(filename):
        # admin klasörü toptan açılmaz: yalnızca bu listedekiler sunulur.
        # dashboard.html burada YOK; ona sadece giriş kontrolü yapan route üzerinden ulaşılır.
        if filename not in PUBLIC_ADMIN_FILES:
            abort(404)
        return send_from_directory(ROOT / "admin", filename)

    @app.get("/css/<path:filename>")
    def css(filename):
        return send_from_directory(ROOT / "css", filename)

    @app.get("/images/<path:filename>")
    def images(filename):
        return send_from_directory(ROOT / "images", filename)

    # --- Giriş / çıkış API'si ---
    @app.post("/api/admin/login")
    def api_login():
        ip = request.remote_addr or "unknown"
        now = time.time()
        count, first = failed_attempts.get(ip, (0, now))
        if now - first > LOCKOUT_SECONDS:
            count, first = 0, now
        if count >= MAX_FAILED_ATTEMPTS:
            wait_min = int((LOCKOUT_SECONDS - (now - first)) // 60) + 1
            return jsonify(ok=False, error=f"Çok fazla hatalı deneme. {wait_min} dakika sonra tekrar deneyin."), 429

        data = request.get_json(silent=True) or {}
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        if not email or not password:
            return jsonify(ok=False, error="E-posta ve şifre gerekli."), 400

        conn = get_connection(app.config["DB_PATH"])
        try:
            row = conn.execute(
                "SELECT id, password_hash FROM admin WHERE lower(email) = ?", (email,)
            ).fetchone()
        finally:
            conn.close()

        # Kullanıcı yoksa da hash hesaplanır: yanıt süresi e-postanın var olup olmadığını ele vermez
        valid = verify_password(password, row["password_hash"] if row else DUMMY_HASH) and row is not None
        if not valid:
            failed_attempts[ip] = (count + 1, first)
            return jsonify(ok=False, error="E-posta veya şifre hatalı."), 401

        failed_attempts.pop(ip, None)
        session.clear()  # eski oturum verisini at
        session.permanent = True
        session["admin_id"] = row["id"]
        return jsonify(ok=True, redirect="/admin/dashboard")

    @app.post("/api/admin/logout")
    def api_logout():
        session.clear()
        return jsonify(ok=True, redirect="/admin/")

    # --- Kategoriler API'si (yalnızca giriş yapmış admin) ---
    def api_login_required(view):
        """API'ler için: girişsiz isteğe yönlendirme değil, 401 JSON döner."""
        @wraps(view)
        def wrapper(*args, **kwargs):
            if "admin_id" not in session:
                return jsonify(ok=False, error="Oturum kapalı. Lütfen tekrar giriş yapın."), 401
            return view(*args, **kwargs)
        return wrapper

    def category_to_dict(row):
        return {
            "id": row["id"],
            "name_tr": row["name_tr"],
            "name_en": row["name_en"],
            "sort_order": row["sort_order"],
            "is_active": bool(row["is_active"]),
            "product_count": row["product_count"],
        }

    # Toplam ürün sayısı: stokta olmayanlar dahil tüm ürünler; LEFT JOIN sayesinde
    # ürünü olmayan kategoriler de 0 ile gelir.
    CATEGORY_SELECT = (
        "SELECT c.id, c.name_tr, c.name_en, c.sort_order, c.is_active, COUNT(p.id) AS product_count "
        "FROM category c LEFT JOIN product p ON p.category_id = c.id "
    )

    @app.get("/api/admin/categories")
    @api_login_required
    def api_list_categories():
        conn = get_connection(app.config["DB_PATH"])
        try:
            rows = conn.execute(CATEGORY_SELECT + "GROUP BY c.id ORDER BY c.sort_order, c.id").fetchall()
        finally:
            conn.close()
        return jsonify(ok=True, categories=[category_to_dict(r) for r in rows])

    def validate_category_fields(data):
        """Ad ve aktiflik alanlarını kontrol eder (ekleme ve düzenleme için ortak).

        Geçerliyse (temizlenmiş değerler, None), değilse (None, hata mesajı) döner.
        """
        values = {}
        for field, label in (("name_tr", "Kategori Adı TR"), ("name_en", "Kategori Adı ENG")):
            value = data.get(field)
            if not isinstance(value, str) or not value.strip():
                return None, f"{label} boş olamaz."
            value = value.strip()
            if len(value) > MAX_CATEGORY_NAME_LENGTH:
                return None, f"{label} en fazla {MAX_CATEGORY_NAME_LENGTH} karakter olabilir."
            values[field] = value

        is_active = data.get("is_active")
        if not isinstance(is_active, bool):
            return None, "Aktiflik değeri geçersiz."
        values["is_active"] = int(is_active)
        return values, None

    def is_id_list(value):
        """Tekrarsız tam sayı listesi mi? (True/False sayı sayılmaz)"""
        return (isinstance(value, list)
                and all(isinstance(i, int) and not isinstance(i, bool) and 1 <= i <= MAX_DB_ID for i in value)
                and len(set(value)) == len(value))

    def list_categories(conn):
        rows = conn.execute(CATEGORY_SELECT + "GROUP BY c.id ORDER BY c.sort_order, c.id").fetchall()
        return [category_to_dict(r) for r in rows]

    OUT_OF_DATE = "Kategori listesi güncel değil (başka bir yerden değişmiş olabilir). Sayfayı yenileyip tekrar deneyin."

    @app.post("/api/admin/categories")
    @api_login_required
    def api_create_category():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(ok=False, error="Geçersiz istek."), 400
        values, error = validate_category_fields(data)
        if error:
            return jsonify(ok=False, error=error), 400

        conn = get_connection(app.config["DB_PATH"])
        try:
            with conn:
                # Yeni kategori en sona eklenir. Sıra tek bir SQL ifadesinde hesaplandığı için
                # aynı anda iki kayıt yapılsa bile iki kategori aynı sırayı alamaz.
                cursor = conn.execute(
                    "INSERT INTO category (name_tr, name_en, is_active, sort_order) "
                    "SELECT ?, ?, ?, COALESCE(MAX(sort_order), 0) + 1 FROM category",
                    (values["name_tr"], values["name_en"], values["is_active"]),
                )
            row = conn.execute(CATEGORY_SELECT + "WHERE c.id = ? GROUP BY c.id", (cursor.lastrowid,)).fetchone()
        finally:
            conn.close()
        return jsonify(ok=True, category=category_to_dict(row)), 201

    @app.post("/api/admin/categories/changes")
    @api_login_required
    def api_save_category_changes():
        """Sağ üstteki Kaydet: bekleyen silme, düzenleme ve sıra değişikliklerini birlikte kaydeder.

        Gövde: {"deletes": [id, ...],
                "updates": [{"id": .., "name_tr": .., "name_en": .., "is_active": ..}, ...],
                "order":   [id, ...],   # silinmeyen TÜM kategoriler, yeni sırasıyla
                "product_orders": [{"category_id": .., "ids": [ürün id, ...]}, ...]}
                # isteğe bağlı: sırası değişen kategorilerin TÜM ürünleri, yeni sırasıyla
        Hepsi tek işlemde yazılır: biri bile başarısız olursa hiçbiri kaydedilmez.
        """
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(ok=False, error="Geçersiz istek."), 400
        deletes = data.get("deletes", [])
        updates = data.get("updates", [])
        order = data.get("order")
        if not is_id_list(deletes) or not is_id_list(order) or not isinstance(updates, list):
            return jsonify(ok=False, error="Geçersiz istek."), 400

        clean_updates = []
        for item in updates:
            if not isinstance(item, dict) or not is_id_list([item.get("id")]):
                return jsonify(ok=False, error="Geçersiz istek."), 400
            values, error = validate_category_fields(item)
            if error:
                return jsonify(ok=False, error=error), 400
            clean_updates.append((values["name_tr"], values["name_en"], values["is_active"], item["id"]))
        update_ids = [u[3] for u in clean_updates]
        if len(set(update_ids)) != len(update_ids) or set(update_ids) & set(deletes):
            return jsonify(ok=False, error="Geçersiz istek."), 400

        product_orders = data.get("product_orders", [])
        if not isinstance(product_orders, list):
            return jsonify(ok=False, error="Geçersiz istek."), 400
        for item in product_orders:
            if (not isinstance(item, dict) or not is_id_list([item.get("category_id")])
                    or not is_id_list(item.get("ids"))):
                return jsonify(ok=False, error="Geçersiz istek."), 400
        product_order_categories = [item["category_id"] for item in product_orders]
        if (len(set(product_order_categories)) != len(product_order_categories)
                or set(product_order_categories) & set(deletes)):
            return jsonify(ok=False, error="Geçersiz istek."), 400

        conn = get_connection(app.config["DB_PATH"])
        try:
            existing = {r["id"] for r in conn.execute("SELECT id FROM category")}
            # Sıra listesi, silinmeyen tüm kategorileri tam olarak bir kez içermeli
            if (not set(deletes) <= existing or not set(update_ids) <= existing
                    or set(order) != existing - set(deletes)):
                return jsonify(ok=False, error=OUT_OF_DATE), 409

            # Ürün sırası: kategorinin ürünlerinin TAMAMI gelmeli (eksik/fazla ürün = liste eski)
            for item in product_orders:
                if item["category_id"] not in existing:
                    return jsonify(ok=False, error=OUT_OF_DATE), 409
                in_db = {r["id"] for r in conn.execute(
                    "SELECT id FROM product WHERE category_id = ?", (item["category_id"],))}
                if set(item["ids"]) != in_db:
                    return jsonify(ok=False, error="Ürün listesi güncel değil (başka bir yerden değişmiş "
                                                   "olabilir). Sayfayı yenileyip tekrar deneyin."), 409

            # Şema, ürünü olan kategorinin silinmesine izin vermiyor (ON DELETE RESTRICT)
            if deletes:
                placeholders = ",".join("?" * len(deletes))
                blocked = conn.execute(
                    f"SELECT c.name_tr, COUNT(p.id) AS n FROM category c "
                    f"JOIN product p ON p.category_id = c.id WHERE c.id IN ({placeholders}) GROUP BY c.id",
                    deletes,
                ).fetchall()
                if blocked:
                    names = ", ".join(f'"{r["name_tr"]}" ({r["n"]} ürün)' for r in blocked)
                    return jsonify(
                        ok=False,
                        error=f"Şu kategoriler içinde ürün olduğu için silinemez: {names}. "
                              "Hiçbir değişiklik kaydedilmedi.",
                    ), 409

            try:
                with conn:  # hepsi birlikte kaydedilir ya da hiçbiri kaydedilmez
                    conn.executemany("DELETE FROM category WHERE id = ?", [(i,) for i in deletes])
                    conn.executemany(
                        "UPDATE category SET name_tr = ?, name_en = ?, is_active = ? WHERE id = ?",
                        clean_updates,
                    )
                    # Sıra 1'den başlayıp boşluksuz yazılır (silinenlerin yeri de kapanır)
                    conn.executemany(
                        "UPDATE category SET sort_order = ? WHERE id = ?",
                        [(position, category_id) for position, category_id in enumerate(order, start=1)],
                    )
                    # Ürünlerin kategori içindeki sırası da 1'den başlayarak yazılır
                    for item in product_orders:
                        conn.executemany(
                            "UPDATE product SET sort_order = ? WHERE id = ?",
                            [(position, product_id) for position, product_id in enumerate(item["ids"], start=1)],
                        )
            except sqlite3.IntegrityError:
                # Kontrolle kayıt arasında silinecek kategoriye ürün eklenmişse
                return jsonify(ok=False, error="Silinecek kategorilerden birine ürün eklenmiş. "
                                               "Hiçbir değişiklik kaydedilmedi."), 409
            categories = list_categories(conn)
        finally:
            conn.close()
        return jsonify(ok=True, categories=categories)

    # --- Ürünler API'si (yalnızca giriş yapmış admin) ---
    @app.errorhandler(413)
    def request_too_large(_error):
        # Flask normalde HTML sayfa döner; panel JSON beklediği için JSON dönülür
        return jsonify(ok=False, error="Fotoğraf en fazla 5 MB olabilir."), 413

    def product_to_dict(row):
        return {
            "id": row["id"],
            "category_id": row["category_id"],
            "name_tr": row["name_tr"],
            "name_en": row["name_en"],
            "description_tr": row["description_tr"],
            "description_en": row["description_en"],
            "price": row["price"],
            "image_path": row["image_path"],
            "is_active": bool(row["is_available"]),   # formdaki "Aktiflik"
            "sort_order": row["sort_order"],
        }

    @app.get("/api/admin/products")
    @api_login_required
    def api_list_products():
        """Ürünler tablosu: tüm ürünler, kategori adıyla birlikte.

        Sıra: önce kategorilerin sırası, kategori içinde ürünün sort_order'ı, sonra eklenme sırası.
        """
        conn = get_connection(app.config["DB_PATH"])
        try:
            rows = conn.execute(
                "SELECT p.*, c.name_tr AS category_name FROM product p "
                "JOIN category c ON c.id = p.category_id "
                "ORDER BY c.sort_order, c.id, p.sort_order, p.id"
            ).fetchall()
        finally:
            conn.close()
        products = [{**product_to_dict(r), "category_name": r["category_name"]} for r in rows]
        return jsonify(ok=True, products=products)

    def validate_product_fields(form):
        """Ürün formundaki yazı alanlarını kontrol eder.

        Geçerliyse (temizlenmiş değerler, None), değilse (None, hata mesajı) döner.
        """
        values = {}
        for field, label in (("name_tr", "Ürün Adı TR"), ("name_en", "Ürün Adı ENG")):
            value = form.get(field, "").strip()
            if not value:
                return None, f"{label} boş olamaz."
            if len(value) > MAX_PRODUCT_NAME_LENGTH:
                return None, f"{label} en fazla {MAX_PRODUCT_NAME_LENGTH} karakter olabilir."
            values[field] = value

        for field, label in (("description_tr", "Açıklama TR"), ("description_en", "Açıklama ENG")):
            value = form.get(field, "").strip()   # açıklama boş olabilir
            if len(value) > MAX_PRODUCT_DESCRIPTION_LENGTH:
                return None, f"{label} en fazla {MAX_PRODUCT_DESCRIPTION_LENGTH} karakter olabilir."
            values[field] = value

        category_id = parse_id(form.get("category_id", ""))
        if category_id is None:
            return None, "Lütfen bir kategori seçin."
        values["category_id"] = category_id

        # Fiyat tam sayı TL: yalnızca rakam (eksi, ondalık ve boşluk kabul edilmez)
        price = form.get("price", "").strip()
        if not price.isascii() or not price.isdecimal():
            return None, "Fiyat 0 ya da daha büyük bir tam sayı olmalı."
        if len(price) > len(str(MAX_PRODUCT_PRICE)):   # dev sayıyı çevirmeye bile çalışma
            return None, f"Fiyat en fazla {MAX_PRODUCT_PRICE} olabilir."
        if int(price) > MAX_PRODUCT_PRICE:
            return None, f"Fiyat en fazla {MAX_PRODUCT_PRICE} olabilir."
        values["price"] = int(price)

        is_active = form.get("is_active")
        if is_active not in ("1", "0"):
            return None, "Aktiflik değeri geçersiz."
        values["is_available"] = int(is_active)
        return values, None

    CATEGORY_GONE = "Seçilen kategori bulunamadı (silinmiş olabilir). Formu kapatıp yeniden açın."
    PRODUCT_GONE = "Ürün bulunamadı (silinmiş olabilir). Sayfayı yenileyin."

    def read_uploaded_photo():
        """Formdaki fotoğraf dosyasını okur (isteğe bağlı).

        (veri, uzantı, hata) döner. Fotoğraf yoksa (None, None, None).
        """
        photo = request.files.get("photo")
        if not photo or not photo.filename:
            return None, None, None
        data = photo.read()
        if len(data) > MAX_PHOTO_BYTES:
            return None, None, "Fotoğraf en fazla 5 MB olabilir."
        ext = detect_image_type(data)
        if ext is None:
            return None, None, "Fotoğraf JPG, PNG ya da WEBP olmalı."
        # Kaydedilen dosya, yüklenen dosya değil: yeniden oluşturulmuş, gizli bilgilerden temizlenmiş hali
        cleaned = clean_photo(data, ext)
        if cleaned is None:
            return None, None, "Fotoğraf açılamadı (dosya bozuk ya da çok büyük olabilir)."
        return cleaned, ext, None

    def save_photo_file(data, ext):
        """Fotoğrafı rastgele bir adla kaydeder. (dosya yolu, veritabanına yazılacak adres) döner.

        Kullanıcının verdiği dosya adı kullanılmaz (çakışma ve güvenlik).
        """
        images_dir = app.config["PRODUCT_IMAGES_DIR"]
        images_dir.mkdir(parents=True, exist_ok=True)
        file_name = f"{secrets.token_hex(16)}.{ext}"
        path = images_dir / file_name
        path.write_bytes(data)
        return path, f"/images/products/{file_name}"

    def delete_photo_file(image_path):
        """Veritabanındaki adrese ait fotoğraf dosyasını siler.

        Yalnızca ürün fotoğrafları klasöründeki dosyalar silinir; adres başka bir yeri
        gösteriyorsa (ör. "../") hiçbir şey yapılmaz.
        """
        prefix = "/images/products/"
        if not image_path or not image_path.startswith(prefix):
            return
        file_name = image_path[len(prefix):]
        if not file_name or "/" in file_name or "\\" in file_name or file_name.startswith("."):
            return
        (app.config["PRODUCT_IMAGES_DIR"] / file_name).unlink(missing_ok=True)

    def category_exists(conn, category_id):
        return conn.execute("SELECT 1 FROM category WHERE id = ?", (category_id,)).fetchone() is not None

    @app.post("/api/admin/products")
    @api_login_required
    def api_create_product():
        """Ürün ekleme formu. Gövde multipart/form-data (fotoğraf dosyası olabildiği için).

        sort_order şimdilik verilmez, veritabanının varsayılanı (0) kalır.
        """
        values, error = validate_product_fields(request.form)
        if error:
            return jsonify(ok=False, error=error), 400
        photo_data, photo_ext, error = read_uploaded_photo()
        if error:
            return jsonify(ok=False, error=error), 400

        conn = get_connection(app.config["DB_PATH"])
        saved_file = None
        try:
            if not category_exists(conn, values["category_id"]):
                return jsonify(ok=False, error=CATEGORY_GONE), 409

            values["image_path"] = None
            if photo_data is not None:
                saved_file, values["image_path"] = save_photo_file(photo_data, photo_ext)

            try:
                with conn:
                    cursor = conn.execute(
                        "INSERT INTO product (category_id, name_tr, name_en, description_tr, description_en, "
                        "price, image_path, is_available) "
                        "VALUES (:category_id, :name_tr, :name_en, :description_tr, :description_en, "
                        ":price, :image_path, :is_available)",
                        values,
                    )
            except sqlite3.IntegrityError:
                # Kontrolle kayıt arasında kategori silinmişse
                return jsonify(ok=False, error=CATEGORY_GONE), 409
            saved_file = None   # kayıt başarılı: fotoğraf kalıcı
            row = conn.execute("SELECT * FROM product WHERE id = ?", (cursor.lastrowid,)).fetchone()
        finally:
            conn.close()
            if saved_file is not None:
                saved_file.unlink(missing_ok=True)   # kayıt olmadıysa fotoğraf da kalmasın
        return jsonify(ok=True, product=product_to_dict(row)), 201

    @app.put("/api/admin/products/<int(max=9223372036854775807):product_id>")
    @api_login_required
    def api_update_product(product_id):
        """Ürün düzenleme formu: değişiklikler hemen kaydedilir. Gövde multipart/form-data.

        Fotoğraf: yeni dosya gelirse eskisinin yerine geçer; remove_photo=1 gelirse kaldırılır;
        ikisi de yoksa eski fotoğraf olduğu gibi kalır.
        """
        values, error = validate_product_fields(request.form)
        if error:
            return jsonify(ok=False, error=error), 400
        photo_data, photo_ext, error = read_uploaded_photo()
        if error:
            return jsonify(ok=False, error=error), 400
        remove_photo = request.form.get("remove_photo") == "1"

        conn = get_connection(app.config["DB_PATH"])
        saved_file = None
        old_photo_to_delete = None
        try:
            current = conn.execute("SELECT image_path FROM product WHERE id = ?", (product_id,)).fetchone()
            if current is None:
                return jsonify(ok=False, error=PRODUCT_GONE), 404
            if not category_exists(conn, values["category_id"]):
                return jsonify(ok=False, error=CATEGORY_GONE), 409

            values["id"] = product_id
            values["image_path"] = current["image_path"]
            if photo_data is not None:
                saved_file, values["image_path"] = save_photo_file(photo_data, photo_ext)
            elif remove_photo:
                values["image_path"] = None

            try:
                with conn:
                    conn.execute(
                        "UPDATE product SET category_id = :category_id, name_tr = :name_tr, name_en = :name_en, "
                        "description_tr = :description_tr, description_en = :description_en, price = :price, "
                        "image_path = :image_path, is_available = :is_available WHERE id = :id",
                        values,
                    )
            except sqlite3.IntegrityError:
                return jsonify(ok=False, error=CATEGORY_GONE), 409
            saved_file = None   # kayıt başarılı: yeni fotoğraf kalıcı
            if current["image_path"] != values["image_path"]:
                old_photo_to_delete = current["image_path"]   # değişti ya da kaldırıldı
            row = conn.execute("SELECT * FROM product WHERE id = ?", (product_id,)).fetchone()
        finally:
            conn.close()
            if saved_file is not None:
                saved_file.unlink(missing_ok=True)   # kayıt olmadıysa yeni fotoğraf da kalmasın
        # Eski fotoğraf ancak kayıt başarılı olduktan sonra silinir
        delete_photo_file(old_photo_to_delete)
        return jsonify(ok=True, product=product_to_dict(row))

    @app.delete("/api/admin/products/<int(max=9223372036854775807):product_id>")
    @api_login_required
    def api_delete_product(product_id):
        """Ürünü hemen siler (fotoğrafıyla birlikte).

        Geçmiş siparişler etkilenmez: order_item'da ürünün adı ve fiyatı kopyalı durur,
        product_id ise şema gereği NULL olur (ON DELETE SET NULL).
        """
        conn = get_connection(app.config["DB_PATH"])
        try:
            current = conn.execute("SELECT image_path FROM product WHERE id = ?", (product_id,)).fetchone()
            if current is None:
                return jsonify(ok=False, error=PRODUCT_GONE), 404
            with conn:
                conn.execute("DELETE FROM product WHERE id = ?", (product_id,))
        finally:
            conn.close()
        delete_photo_file(current["image_path"])
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
