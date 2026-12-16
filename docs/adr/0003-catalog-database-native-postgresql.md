# ADR-0003: Catalog database on native PostgreSQL 17

- **Status:** Accepted
- **Date:** 2026-12-14
- **Amends:** ADR-0001, decision 2 (PostgreSQL in Docker Compose)

## Context

Phase 2 needs a product catalog that is the single source of truth for product names,
specifications, prices and stock (CLAUDE.md, rule 2). ADR-0001 planned PostgreSQL inside
Docker Compose. On 2026-12-14 the development machine showed:

- PostgreSQL 17 already installed and running as the Windows service `postgresql-x64-17`.
- The Docker Desktop engine not running.
- About 2 GB of free RAM, which the local LLM also needs (ADR-0001).

Docker Desktop runs a Linux VM that reserves 1–2 GB of RAM, which competes with the model.

## Decision

1. Use the **native PostgreSQL 17** service for development.
2. Use a dedicated database `hw_store` and a dedicated login role `hw_app` with rights on that
   database only. The application never connects as the `postgres` superuser.
3. Keep the connection string in a local `.env` file (`DATABASE_URL`), which git ignores.
   A committed `.env.example` documents the variable without a password.
4. Write the schema as **plain, numbered SQL migration files** (`db/migrations/NNN_name.sql`),
   applied in order by a small script. Use only standard PostgreSQL features, so the same files
   work in a Docker container later.
5. Access the database from Python with **psycopg 3** (LGPL-3.0, used as an unmodified library).

## Consequences

- No extra RAM for containers; the model keeps the memory it needs.
- Setup is specific to this machine. Docker Compose packaging returns in Phase 7 for a
  reproducible demo, using the same migration files.
- Plain SQL keeps the schema visible and teaches the database directly. If migrations become
  hard to manage, Alembic (MIT) is the planned upgrade.
- The database password exists only in `.env` and in PostgreSQL. It is never committed or
  written in documents.

## Alternatives considered

- **PostgreSQL in Docker Compose (ADR-0001 plan):** reproducible, but costs RAM now and needs
  the Docker engine. Deferred to Phase 7.
- **SQLite:** simplest (one file, no server), but less like a real customer system, with
  weaker typing and constraints. Rejected for the learning goal.
- **An ORM (SQLAlchemy, MIT):** useful later, but hides the SQL while the schema is being
  learned. Not used in Phase 2.
