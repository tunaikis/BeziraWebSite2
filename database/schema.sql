-- Bezira sipariş sitesi - SQLite şeması
-- Para alanları kuruş cinsinden INTEGER (380,00 TL -> 38000).
-- Tarih-saat alanları ISO 8601, Türkiye saati (UTC+3, yaz saati yok), ör. 2026-12-13T14:30:00+03:00.

-- 1. category: menü kategorileri
CREATE TABLE IF NOT EXISTS category (
    id          INTEGER PRIMARY KEY,
    name_tr     TEXT    NOT NULL,
    name_en     TEXT    NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0,
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
) STRICT;

-- 2. product: menüdeki ürünler
CREATE TABLE IF NOT EXISTS product (
    id              INTEGER PRIMARY KEY,
    category_id     INTEGER NOT NULL REFERENCES category(id) ON DELETE RESTRICT,
    name_tr         TEXT    NOT NULL,
    name_en         TEXT    NOT NULL,
    description_tr  TEXT    NOT NULL DEFAULT '',
    description_en  TEXT    NOT NULL DEFAULT '',
    price           INTEGER NOT NULL CHECK (price >= 0),
    image_path      TEXT,
    is_available    INTEGER NOT NULL DEFAULT 1 CHECK (is_available IN (0, 1)),
    sort_order      INTEGER NOT NULL DEFAULT 0
) STRICT;

-- 3. delivery_zone: teslimat bölgeleri (teslimat ücreti yok)
CREATE TABLE IF NOT EXISTS delivery_zone (
    id                    INTEGER PRIMARY KEY,
    name                  TEXT    NOT NULL UNIQUE,
    polygon               TEXT    NOT NULL CHECK (json_valid(polygon)),
    min_order_amount      INTEGER NOT NULL CHECK (min_order_amount >= 0),
    avg_delivery_minutes  INTEGER NOT NULL CHECK (avg_delivery_minutes > 0),
    is_active             INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1))
) STRICT;

-- 4. orders: siparişler (ORDER, SQL'de ayrılmış kelime olduğu için "orders")
CREATE TABLE IF NOT EXISTS orders (
    id              INTEGER PRIMARY KEY,
    order_number    TEXT    NOT NULL UNIQUE,
    customer_name   TEXT    NOT NULL,
    phone           TEXT    NOT NULL,
    latitude        REAL    NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude       REAL    NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    address_note    TEXT    NOT NULL DEFAULT '',
    zone_id         INTEGER NOT NULL REFERENCES delivery_zone(id) ON DELETE RESTRICT,
    payment_method  TEXT    NOT NULL CHECK (payment_method IN ('cash', 'card')),
    customer_note   TEXT    NOT NULL DEFAULT '',
    total           INTEGER NOT NULL CHECK (total >= 0),
    status          TEXT    NOT NULL DEFAULT 'new'
                    CHECK (status IN ('new', 'confirmed', 'on_the_way', 'delivered', 'cancelled')),
    language        TEXT    NOT NULL DEFAULT 'tr' CHECK (language IN ('tr', 'en')),
    kvkk_accepted   INTEGER NOT NULL CHECK (kvkk_accepted = 1),
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+03:00', 'now', '+3 hours'))
) STRICT;

-- 5. order_item: sipariş kalemleri (ad ve fiyat sipariş anındaki kopyadır)
CREATE TABLE IF NOT EXISTS order_item (
    id            INTEGER PRIMARY KEY,
    order_id      INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id    INTEGER REFERENCES product(id) ON DELETE SET NULL,
    product_name  TEXT    NOT NULL,
    unit_price    INTEGER NOT NULL CHECK (unit_price >= 0),
    quantity      INTEGER NOT NULL CHECK (quantity > 0),
    line_total    INTEGER NOT NULL CHECK (line_total >= 0 AND line_total = unit_price * quantity)
) STRICT;

-- 6. business_settings: işletme ayarları (yalnızca tek satır)
CREATE TABLE IF NOT EXISTS business_settings (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    whatsapp_number   TEXT    NOT NULL,
    accepting_orders  INTEGER NOT NULL DEFAULT 1 CHECK (accepting_orders IN (0, 1))
) STRICT;

-- 7. opening_hours: çalışma saatleri (0 = Pazartesi ... 6 = Pazar)
-- close_time, open_time'dan küçük olabilir (gece yarısından sonra kapanış).
CREATE TABLE IF NOT EXISTS opening_hours (
    id          INTEGER PRIMARY KEY,
    weekday     INTEGER NOT NULL UNIQUE CHECK (weekday BETWEEN 0 AND 6),
    open_time   TEXT    NOT NULL,
    close_time  TEXT    NOT NULL
) STRICT;

-- 8. admin: admin paneli kullanıcıları (diğer tablolardan bağımsız)
-- Şifre asla düz metin saklanmaz; yalnızca hash'i tutulur.
CREATE TABLE IF NOT EXISTS admin (
    id             INTEGER PRIMARY KEY,
    email          TEXT    NOT NULL UNIQUE,
    password_hash  TEXT    NOT NULL,
    created_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+03:00', 'now', '+3 hours')),
    updated_at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%S+03:00', 'now', '+3 hours'))
) STRICT;

-- İndeksler
CREATE INDEX IF NOT EXISTS idx_product_category_id   ON product(category_id);
CREATE INDEX IF NOT EXISTS idx_orders_created_at     ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_status         ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_zone_id        ON orders(zone_id);
CREATE INDEX IF NOT EXISTS idx_order_item_order_id   ON order_item(order_id);
CREATE INDEX IF NOT EXISTS idx_order_item_product_id ON order_item(product_id);
