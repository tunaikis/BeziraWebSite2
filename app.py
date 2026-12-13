"""Bezira web sunucusu (Flask).

Çalıştırma (proje kökünden):  python app.py
Sonra tarayıcıda:              http://127.0.0.1:5000/admin/

Yalnızca açıkça listelenen dosyalar sunulur; bezira.db, .py dosyaları gibi
proje kökündeki diğer dosyalara tarayıcıdan erişilemez.
"""
import os
import secrets
import sys
import time
from datetime import timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, abort, jsonify, redirect, request, send_from_directory, session

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "database"))

from db import DB_PATH, get_connection  # noqa: E402
from passwords import DUMMY_HASH, verify_password  # noqa: E402

# --- Brute-force koruması: aynı IP'den çok fazla hatalı denemeyi geçici engelle ---
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60

# admin klasöründen giriş yapmadan sunulabilecek dosyalar (izin listesi)
PUBLIC_ADMIN_FILES = {"admin.css", "admin-login.js", "dashboard.css", "dashboard.js"}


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
    app = Flask(__name__, static_folder=None)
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
        response = send_from_directory(ROOT / "admin", "dashboard.html")
        response.headers["Cache-Control"] = "no-store"  # çıkıştan sonra "geri" ile görünmesin
        return response

    @app.get("/admin/<filename>")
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

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5000, debug=False)
