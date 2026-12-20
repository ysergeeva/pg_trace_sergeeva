-- Demo target workload database with intentional performance bottlenecks

CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

DROP TABLE IF EXISTS order_items CASCADE;
DROP TABLE IF EXISTS orders CASCADE;
DROP TABLE IF EXISTS products CASCADE;
DROP TABLE IF EXISTS customers CASCADE;
DROP TABLE IF EXISTS event_logs CASCADE;

CREATE TABLE customers (
    id BIGSERIAL PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    full_name VARCHAR(255) NOT NULL,
    region VARCHAR(64) NOT NULL,
    tier VARCHAR(32) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE products (
    id BIGSERIAL PRIMARY KEY,
    sku VARCHAR(64) NOT NULL,
    category VARCHAR(64) NOT NULL,
    title VARCHAR(255) NOT NULL,
    price NUMERIC(10, 2) NOT NULL,
    stock_qty INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE orders (
    id BIGSERIAL PRIMARY KEY,
    customer_id BIGINT NOT NULL REFERENCES customers(id),
    status VARCHAR(32) NOT NULL,
    region VARCHAR(64) NOT NULL,
    total_amount NUMERIC(12, 2) NOT NULL,
    payment_method VARCHAR(32) NOT NULL,
    created_at TIMESTAMP NOT NULL
);

CREATE TABLE order_items (
    id BIGSERIAL PRIMARY KEY,
    order_id BIGINT NOT NULL REFERENCES orders(id),
    product_id BIGINT NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price NUMERIC(10, 2) NOT NULL
);

CREATE TABLE event_logs (
    id BIGSERIAL PRIMARY KEY,
    service_name VARCHAR(64) NOT NULL,
    severity VARCHAR(16) NOT NULL,
    source_tag VARCHAR(64) NOT NULL,
    payload JSONB NOT NULL,
    created_at TIMESTAMP NOT NULL
);

-- Seed customers (40,000 rows)
INSERT INTO customers (email, full_name, region, tier, created_at)
SELECT
    'user_' || g || '@example.org',
    'Customer #' || g,
    (ARRAY['eu-west', 'eu-central', 'us-east', 'ap-south', 'ru-msk'])[1 + (g % 5)],
    (ARRAY['free', 'standard', 'premium', 'enterprise'])[1 + (g % 4)],
    NOW() - ((g % 365) || ' days')::interval
FROM generate_series(1, 40000) AS g;

-- Seed products (10,000 rows)
INSERT INTO products (sku, category, title, price, stock_qty)
SELECT
    'SKU-' || LPAD(g::text, 6, '0'),
    (ARRAY['electronics', 'books', 'clothing', 'home', 'sports'])[1 + (g % 5)],
    'Product Item ' || g,
    ROUND((10 + (g % 500) * 1.37)::numeric, 2),
    (g * 7) % 200
FROM generate_series(1, 10000) AS g;

-- Seed orders (180,000 rows) - intentionally without secondary indexes
INSERT INTO orders (customer_id, status, region, total_amount, payment_method, created_at)
SELECT
    1 + ((g * 37) % 40000),
    (ARRAY['pending', 'paid', 'shipped', 'delivered', 'cancelled'])[1 + (g % 5)],
    (ARRAY['eu-west', 'eu-central', 'us-east', 'ap-south', 'ru-msk'])[1 + ((g / 5) % 5)],
    ROUND((25 + (g % 1200) * 1.15)::numeric, 2),
    (ARRAY['card', 'sbp', 'invoice', 'wallet'])[1 + (g % 4)],
    NOW() - ((g % 720) || ' hours')::interval
FROM generate_series(1, 180000) AS g;

-- Seed order_items (360,000 rows) - intentionally without FK indexes
INSERT INTO order_items (order_id, product_id, quantity, unit_price)
SELECT
    1 + (g % 180000),
    1 + ((g * 13) % 10000),
    1 + (g % 4),
    ROUND((15 + (g % 250) * 0.9)::numeric, 2)
FROM generate_series(1, 360000) AS g;

-- Seed event_logs (120,000 rows)
INSERT INTO event_logs (service_name, severity, source_tag, payload, created_at)
SELECT
    (ARRAY['auth', 'billing', 'checkout', 'catalog', 'notifier'])[1 + (g % 5)],
    (ARRAY['INFO', 'WARN', 'ERROR', 'DEBUG'])[1 + (g % 4)],
    'tag-' || (g % 12),
    jsonb_build_object(
        'request_id', 'req-' || g,
        'latency_ms', (g * 19) % 1500,
        'status_code', CASE WHEN g % 11 = 0 THEN 500 ELSE 200 END
    ),
    NOW() - ((g % 1440) || ' minutes')::interval
FROM generate_series(1, 120000) AS g;

-- One unused index for unused-index rule demonstration
CREATE INDEX idx_event_logs_unused_source ON event_logs(source_tag);

ANALYZE;
