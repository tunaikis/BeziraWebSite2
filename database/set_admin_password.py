"""Admin ekler ya da var olan adminin şifresini değiştirir.

Çalıştırma (proje kökünden):  python database/set_admin_password.py
E-posta ve şifre sorulur; şifre ekranda görünmez ve yalnızca hash'i kaydedilir.
"""
from getpass import getpass

from db import get_connection
from passwords import hash_password

MIN_LENGTH = 8


def main():
    email = input("E-posta: ").strip().lower()
    if not email:
        print("E-posta boş olamaz.")
        return
    password = getpass("Şifre: ")
    if len(password) < MIN_LENGTH:
        print(f"Şifre en az {MIN_LENGTH} karakter olmalı.")
        return
    if getpass("Şifre (tekrar): ") != password:
        print("Şifreler eşleşmiyor.")
        return

    conn = get_connection()
    try:
        with conn:
            conn.execute(
                "INSERT INTO admin (email, password_hash) VALUES (?, ?) "
                "ON CONFLICT(email) DO UPDATE SET password_hash = excluded.password_hash, "
                "updated_at = strftime('%Y-%m-%dT%H:%M:%S+03:00', 'now', '+3 hours')",
                (email, hash_password(password)),
            )
    finally:
        conn.close()
    print(f"Kaydedildi: {email}")


if __name__ == "__main__":
    main()
