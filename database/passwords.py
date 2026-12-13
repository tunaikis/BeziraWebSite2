"""Admin şifrelerini hash'leme ve doğrulama.

Format: scrypt$N$r$p$<salt_hex>$<hash_hex>
  - salt: 16 rastgele bayt (hex olarak 32 karakter)
  - hash: hashlib.scrypt çıktısı, 64 bayt (hex olarak 128 karakter)
Şifre asla düz metin saklanmaz.
"""
import hashlib
import hmac
import secrets

N, R, P = 16384, 8, 1
DKLEN = 64
SALT_BYTES = 16


def _scrypt(password, salt, n, r, p, dklen):
    return hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p,
        dklen=dklen, maxmem=256 * 1024 * 1024,
    )


def hash_password(password):
    salt = secrets.token_bytes(SALT_BYTES)
    digest = _scrypt(password, salt, N, R, P, DKLEN)
    return f"scrypt${N}${R}${P}${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    """Şifre hash ile eşleşiyorsa True. Bozuk/tanınmayan formatta False döner."""
    try:
        algo, n, r, p, salt_hex, hash_hex = stored.split("$")
        if algo != "scrypt":
            return False
        expected = bytes.fromhex(hash_hex)
        actual = _scrypt(password, bytes.fromhex(salt_hex), int(n), int(r), int(p), len(expected))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# Kullanıcı bulunamadığında da aynı süre harcansın diye (e-posta tahminini zorlaştırır)
DUMMY_HASH = hash_password(secrets.token_hex(16))
