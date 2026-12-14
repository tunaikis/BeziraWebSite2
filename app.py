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
from datetime import timedelta
from functools import wraps
from pathlib import Path

from flask import (Flask, abort, jsonify, make_response, redirect, render_template, request,
                   send_from_directory, session)

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "database"))

from db import DB_PATH, get_connection  # noqa: E402
from passwords import DUMMY_HASH, verify_password  # noqa: E402

# --- Brute-force koruması: aynı IP'den çok fazla hatalı denemeyi geçici engelle ---
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60

MAX_CATEGORY_NAME_LENGTH = 100  # formdaki maxlength ile aynı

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


def create_app(db_path=DB_PATH, secret_key=None):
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
    )
    failed_attempts = {}  # ip -> (deneme sayısı, ilk hatalı deneme zamanı)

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
                and all(isinstance(i, int) and not isinstance(i, bool) for i in value)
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
                "order":   [id, ...]}   # silinmeyen TÜM kategoriler, yeni sırasıyla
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

        conn = get_connection(app.config["DB_PATH"])
        try:
            existing = {r["id"] for r in conn.execute("SELECT id FROM category")}
            # Sıra listesi, silinmeyen tüm kategorileri tam olarak bir kez içermeli
            if (not set(deletes) <= existing or not set(update_ids) <= existing
                    or set(order) != existing - set(deletes)):
                return jsonify(ok=False, error=OUT_OF_DATE), 409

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
            except sqlite3.IntegrityError:
                # Kontrolle kayıt arasında silinecek kategoriye ürün eklenmişse
                return jsonify(ok=False, error="Silinecek kategorilerden birine ürün eklenmiş. "
                                               "Hiçbir değişiklik kaydedilmedi."), 409
            categories = list_categories(conn)
        finally:
            conn.close()
        return jsonify(ok=True, categories=categories)

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
