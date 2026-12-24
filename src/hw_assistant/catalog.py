"""Read-only access to the store catalog (PostgreSQL, ADR-0003).

The catalog is the single source of truth for products. Everything the assistant says about a
product (name, specs, price, stock) must come from a Product returned here, never from the LLM.

Security rule: customer-derived values (budget, RAM, ...) are always passed as query
PARAMETERS, never formatted into the SQL text. Only fixed column names written in this file
appear in the SQL, so a message such as "'; DROP TABLE products; --" cannot change a query.
"""

import os
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

import psycopg
from dotenv import load_dotenv
from psycopg.rows import class_row

ProductType = Literal["laptop", "desktop"]


@dataclass(frozen=True)
class Product:
    id: int
    code: str
    type: ProductType
    make: str
    model: str
    sub_model: str | None
    specs: str
    cpu: str
    cpu_tier: int
    gpu: str
    gpu_tier: int
    gpu_vram_gb: int | None
    ram_gb: int
    storage_gb: int
    screen_inches: Decimal | None
    weight_kg: Decimal | None
    price: Decimal  # AED, VAT included
    image: str
    stock: int

    @property
    def in_stock(self) -> bool:
        return self.stock > 0

    @property
    def is_mac(self) -> bool:
        return self.make.lower() == "apple"

    @property
    def name(self) -> str:
        return " ".join(p for p in (self.make, self.model, self.sub_model) if p)


_COLUMNS = (
    "id, code, type, make, model, sub_model, specs, cpu, cpu_tier, gpu, gpu_tier, gpu_vram_gb, "
    "ram_gb, storage_gb, screen_inches, weight_kg, price, image, stock"
)


def connect() -> psycopg.Connection:
    """Open a connection using DATABASE_URL from the environment or the local .env file."""
    load_dotenv()  # does not override variables that are already set
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and set the hw_app password.")
    return psycopg.connect(url)


def get_product(conn: psycopg.Connection, code: str) -> Product | None:
    with conn.cursor(row_factory=class_row(Product)) as cur:
        cur.execute(f"SELECT {_COLUMNS} FROM products WHERE code = %s", (code,))
        return cur.fetchone()


def find_products(
    conn: psycopg.Connection,
    *,
    product_type: ProductType | None = None,
    max_price: Decimal | float | None = None,
    min_ram_gb: int | None = None,
    min_storage_gb: int | None = None,
    min_cpu_tier: int | None = None,
    min_gpu_tier: int | None = None,
    max_weight_kg: Decimal | float | None = None,
    in_stock_only: bool = True,
    limit: int = 20,
) -> list[Product]:
    """Products that meet every given minimum, cheapest first.

    This is plain filtering. Ranking and "best fit" scoring belong to Phase 4.
    """
    conditions, params = [], []
    for column, op, value in (
        ("type", "=", product_type),
        ("price", "<=", max_price),
        ("ram_gb", ">=", min_ram_gb),
        ("storage_gb", ">=", min_storage_gb),
        ("cpu_tier", ">=", min_cpu_tier),
        ("gpu_tier", ">=", min_gpu_tier),
        ("weight_kg", "<=", max_weight_kg),
    ):
        if value is not None:
            conditions.append(f"{column} {op} %s")  # column and op are fixed strings from this file
            params.append(value)
    if in_stock_only:
        conditions.append("stock > 0")
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(limit)
    with conn.cursor(row_factory=class_row(Product)) as cur:
        cur.execute(f"SELECT {_COLUMNS} FROM products {where} ORDER BY price, id LIMIT %s", params)
        return cur.fetchall()
