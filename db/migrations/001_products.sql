-- 001_products.sql: the store catalog (Phase 2).
-- One table holds the full product information. It is the single source of truth for
-- product names, specifications, prices and stock (CLAUDE.md, rule 2; ADR-0003).
--
-- Apply:
--   "C:\Program Files\PostgreSQL\17\bin\psql.exe" -U hw_app -d hw_store -v ON_ERROR_STOP=1 -f db/migrations/001_products.sql
--
-- Performance tiers (1-5) make CPUs and GPUs comparable by code. They are assigned by us,
-- from general market position, and the full mapping lives in db/seed/generate_products_seed.py.
--   CPU tier: 1 basic (N-series, entry U-series)      2 everyday (U-series i5/i7, Snapdragon X Plus)
--             3 strong (H-series i5/Ultra 5-7, M4)    4 high (HX i7, Ultra 9, M4 Pro, desktop i7)
--             5 top (i9 HX/K, M4 Max)
--   GPU tier: 1 basic built-in (Intel UHD, Radeon 610M) 2 good built-in (Iris Xe, Arc, 780M, Apple M)
--             3 entry dedicated (RTX 2050-4050, 5050)    4 mid (RTX 4060-4070, M4 Pro, RTX 2000-3000 Ada)
--             5 high (RTX 4070 Super and up, 4080-4090, M4 Max)

CREATE TABLE products (
    id            integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    -- Unique product code (SKU), so the assistant and the database name exactly one product.
    code          text NOT NULL UNIQUE,

    -- V1 sells complete computers only. text + CHECK instead of an ENUM: adding a type later
    -- is one ALTER of the constraint, while ENUM values cannot be removed or reordered easily.
    type          text NOT NULL CHECK (type IN ('laptop', 'desktop')),
    make          text NOT NULL,
    model         text NOT NULL,
    sub_model     text,

    -- Human-readable summary shown to customers. Code never filters on this text;
    -- it filters on the structured columns below.
    specs         text NOT NULL,

    cpu           text NOT NULL,
    cpu_tier      smallint NOT NULL CHECK (cpu_tier BETWEEN 1 AND 5),
    gpu           text NOT NULL,
    gpu_tier      smallint NOT NULL CHECK (gpu_tier BETWEEN 1 AND 5),
    -- Dedicated graphics memory. NULL = built-in graphics sharing system memory.
    gpu_vram_gb   smallint CHECK (gpu_vram_gb > 0),

    ram_gb        smallint NOT NULL CHECK (ram_gb > 0),
    storage_gb    integer  NOT NULL CHECK (storage_gb > 0),   -- SSD capacity

    -- Desktops have no built-in screen or battery and their weight does not matter,
    -- except all-in-one desktops, which have a screen. A laptop must have both values.
    screen_inches numeric(3,1) CHECK (screen_inches BETWEEN 10 AND 35),
    weight_kg     numeric(4,2) CHECK (weight_kg > 0),
    CONSTRAINT laptop_has_screen_and_weight
        CHECK (type <> 'laptop' OR (screen_inches IS NOT NULL AND weight_kg IS NOT NULL)),

    -- Money is numeric, never float: float stores binary approximations
    -- (0.1 + 0.2 = 0.30000000000000004), so totals and VAT would drift.
    -- AED, VAT-inclusive consumer price (CLAUDE.md, rule 9).
    price         numeric(10,2) NOT NULL CHECK (price > 0),

    -- Link to the product image. Local placeholder paths, not manufacturer URLs
    -- (copyright, and external links break).
    image         text NOT NULL,

    -- A quantity, not a true/false flag: the store needs to know how many are left,
    -- and "in stock" is simply stock > 0.
    stock         integer NOT NULL CHECK (stock >= 0)
);

-- Phase 4 searches filter on these columns.
CREATE INDEX products_type_price_idx ON products (type, price);
CREATE INDEX products_tiers_idx ON products (cpu_tier, gpu_tier);
