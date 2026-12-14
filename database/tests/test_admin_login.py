"""Admin giriş backend'ini geçici bir veritabanıyla test eder (bezira.db'ye dokunmaz).

Çalıştırma (proje kökünden):  python database/tests/test_admin_login.py
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent  # proje kökü
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "database"))

from app import MAX_FAILED_ATTEMPTS, create_app  # noqa: E402
from db import get_connection  # noqa: E402
from passwords import hash_password, verify_password  # noqa: E402

results = []


def check(label, ok, detail=""):
    results.append(ok)
    print(f"[{'GEÇTİ' if ok else 'KALDI'}] {label}" + (f"  ->  {detail}" if detail else ""))


tmp = tempfile.TemporaryDirectory()
db_path = Path(tmp.name) / "test.db"
conn = get_connection(db_path)
conn.executescript((ROOT / "database" / "schema.sql").read_text(encoding="utf-8"))
conn.execute("INSERT INTO admin (email, password_hash) VALUES (?, ?)",
             ("admin@example.com", hash_password("dogru-sifre-123")))
conn.commit()
conn.close()

# 1. Hash fonksiyonları
h = hash_password("abc12345")
parts = h.split("$")
check("Hash formatı scrypt$16384$8$1$salt$hash", parts[:4] == ["scrypt", "16384", "8", "1"]
      and len(parts[4]) == 32 and len(parts[5]) == 128)
check("Doğru şifre doğrulanır", verify_password("abc12345", h))
check("Yanlış şifre reddedilir", not verify_password("abc12346", h))
check("Bozuk hash reddedilir (hata vermez)", not verify_password("x", "bozuk"))

app = create_app(db_path=db_path, secret_key="test-key")
client = app.test_client()

# 2. Girişsiz dashboard'a erişim
r = client.get("/admin/dashboard")
check("Girişsiz dashboard -> giriş sayfasına yönlendirir", r.status_code == 302 and r.location.endswith("/admin/"))

# 3. Hatalı girişler
r = client.post("/api/admin/login", json={"email": "admin@example.com", "password": "yanlis"})
check("Yanlış şifre -> 401", r.status_code == 401 and r.json["ok"] is False)
r = client.post("/api/admin/login", json={"email": "yok@example.com", "password": "dogru-sifre-123"})
check("Olmayan e-posta -> 401", r.status_code == 401)
r = client.post("/api/admin/login", json={"email": "", "password": ""})
check("Boş alanlar -> 400", r.status_code == 400)

# CSRF: başka bir sitenin HTML formu JSON gönderemez; doğru şifreyle bile form isteği reddedilmeli
creds = {"email": "admin@example.com", "password": "dogru-sifre-123"}
r = client.post("/api/admin/login", data=creds)
check("Form verisiyle giriş (doğru şifreyle bile) -> 400", r.status_code == 400)
r = client.post("/api/admin/login", data=f'{{"email":"{creds["email"]}","password":"{creds["password"]}"}}',
                content_type="text/plain")
check("text/plain olarak gönderilen JSON ile giriş -> 400", r.status_code == 400)
r = client.get("/admin/dashboard")
check("Hatalı girişlerden sonra dashboard hâlâ kapalı", r.status_code == 302)

# 4. Doğru giriş (e-posta büyük harf/boşlukla da çalışmalı)
r = client.post("/api/admin/login", json={"email": "  Admin@Example.com ", "password": "dogru-sifre-123"})
check("Doğru bilgiler -> 200 ve dashboard yönlendirmesi", r.status_code == 200 and r.json["redirect"] == "/admin/dashboard")
cookie = r.headers.get("Set-Cookie", "")
check("Oturum çerezi HttpOnly ve SameSite=Lax", "HttpOnly" in cookie and "SameSite=Lax" in cookie)
r = client.get("/admin/dashboard")
check("Girişten sonra dashboard açılır", r.status_code == 200 and b"Admin Paneli" in r.data)
check("Dashboard'da çıkış butonu var", b'id="logout-button"' in r.data)
check("Dashboard iframe'e gömülemez (X-Frame-Options: DENY)", r.headers.get("X-Frame-Options") == "DENY")
check("Dashboard iframe'e gömülemez (frame-ancestors 'none')",
      "frame-ancestors 'none'" in r.headers.get("Content-Security-Policy", ""))
check("Tarayıcı dosya türü tahmin etmez (nosniff)", r.headers.get("X-Content-Type-Options") == "nosniff")
r_login_page = app.test_client().get("/admin/")
check("Giriş sayfası da iframe'e gömülemez", r_login_page.headers.get("X-Frame-Options") == "DENY")
r = client.get("/admin/")
check("Girişliyken giriş sayfası dashboard'a yönlendirir", r.status_code == 302)

# 5. Çıkış
r = client.post("/api/admin/logout")
check("Çıkış -> 200 ve giriş sayfasına yönlendirme", r.status_code == 200 and r.json["redirect"] == "/admin/")
check("Çıkışta oturum çerezi tarayıcıdan silinir", "session=;" in r.headers.get("Set-Cookie", ""))
r = client.get("/admin/dashboard")
check("Çıkıştan sonra dashboard kapalı", r.status_code == 302)

# 6. Hassas dosyalar sunulmuyor
for path in ["/bezira.db", "/app.py", "/database/db.py", "/.secret_key", "/admin/index.html"]:
    check(f"{path} erişilemez", client.get(path).status_code == 404)
check("/css/../app.py erişilemez", client.get("/css/../app.py").status_code == 404)
check("/admin/../app.py erişilemez", client.get("/admin/../app.py").status_code == 404)
check("Girişsiz /admin/dashboard.html erişilemez", client.get("/admin/dashboard.html").status_code == 404)
check("Bölüm HTML'i (kategoriler.html) tek başına sunulmaz",
      client.get("/admin/dashboard-kategoriler/kategoriler.html").status_code == 404)
check("/admin/dashboard-kategoriler/../../app.py erişilemez",
      client.get("/admin/dashboard-kategoriler/../../app.py").status_code == 404)

# Giriş sayfasının ihtiyaç duyduğu dosyalar girişsiz de yüklenebilmeli
for path in ["/admin/admin.css", "/admin/admin-login.js", "/admin/dashboard.css", "/admin/dashboard.js",
             "/admin/dashboard-kategoriler/kategoriler.css", "/admin/dashboard-kategoriler/kategoriler.js",
             "/admin/dashboard-urunler/urunler.css", "/admin/dashboard-urunler/urunler.js",
             "/css/style.css", "/images/logo.png"]:
    check(f"{path} yüklenir", client.get(path).status_code == 200)

# 7. Brute-force kilidi
client2 = app.test_client()
for _ in range(MAX_FAILED_ATTEMPTS):
    client2.post("/api/admin/login", json={"email": "x@y.com", "password": "yanlis"},
                 environ_base={"REMOTE_ADDR": "10.0.0.9"})
r = client2.post("/api/admin/login", json={"email": "admin@example.com", "password": "dogru-sifre-123"},
                 environ_base={"REMOTE_ADDR": "10.0.0.9"})
check(f"{MAX_FAILED_ATTEMPTS} hatalı denemeden sonra doğru şifre de kilitli -> 429", r.status_code == 429)

tmp.cleanup()
print(f"\n{sum(results)}/{len(results)} test geçti.")
sys.exit(0 if all(results) else 1)
