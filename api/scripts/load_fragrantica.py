"""Seed the Supabase catalog from Olga G.'s Fragrantica dataset on Kaggle.

Source: kaggle.com/datasets/olgagmiufana1/fragrantica-com-fragrance-dataset
License: CC BY-NC-SA 4.0. Credit the dataset in the app, and keep the product non-commercial while it's loaded.

Inputs (put both in api/data/, which is gitignored):
  fra_cleaned.csv   structured notes/accords/gender/year (';'-separated, cp1252), slug-style names
  fra_perfumes.csv  only used for properly written display names, joined on Fragrantica's numeric id

Only factual fields are stored: name, brand, year, gender, notes, accords.
Descriptions, ratings and perfumers are not.

Usage (from api/):
  .venv/bin/python -m scripts.load_fragrantica --dry-run --limit 200
  .venv/bin/python -m scripts.load_fragrantica
"""

import argparse
import csv
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

from app.embeddings import MODEL_NAME, embed_documents, perfume_document

SOURCE = "fragrantica_kaggle"
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
BATCH = 500

ID_RE = re.compile(r"-(\d+)\.html$")
GENDER_SUFFIX_RE = re.compile(r"\s*for (women and men|women|men)\s*$", re.I)
GENDER_MAP = {"women": "women", "men": "men", "unisex": "unisex"}

COLUMNS = ["name", "brand", "release_year", "gender", "top_notes", "heart_notes", "base_notes",
           "accords", "source", "source_ref", "embedding_model", "embedding"]
COLUMN_TYPES = ["text", "text", "int4", "text", "text[]", "text[]", "text[]",
                "text[]", "text", "text", "text", "vector"]

STAGING_SQL = """
create temp table if not exists perfume_staging (
  name text, brand text, release_year int, gender text,
  top_notes text[], heart_notes text[], base_notes text[], accords text[],
  source text, source_ref text, embedding_model text, embedding vector(384)
) on commit delete rows
"""

MERGE_SQL = f"""
insert into public.perfumes ({", ".join(COLUMNS)})
select {", ".join(COLUMNS)} from perfume_staging
on conflict (lower(name), lower(brand), lower(coalesce(concentration, '')))
do update set
  release_year    = excluded.release_year,
  gender          = excluded.gender,
  top_notes       = excluded.top_notes,
  heart_notes     = excluded.heart_notes,
  base_notes      = excluded.base_notes,
  accords         = excluded.accords,
  source_ref      = excluded.source_ref,
  embedding_model = excluded.embedding_model,
  embedding       = excluded.embedding
"""

# Detect a silently dropped connection in ~1-2 minutes instead of hanging forever.
CONNECT_KWARGS = dict(connect_timeout=20, keepalives=1, keepalives_idle=30, keepalives_interval=10, keepalives_count=5)
MAX_ATTEMPTS = 5


def norm(s: str) -> str:
    """Accent/punctuation-insensitive form for comparing names."""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def split_list(value):
    value = (value or "").strip()
    if not value or value.lower() == "unknown":
        return []
    seen, out = set(), []
    for item in value.split(","):
        item = item.strip()
        if item and item.lower() != "unknown" and item.lower() not in seen:
            seen.add(item.lower())
            out.append(item)
    return out


def fragrantica_id(url):
    m = ID_RE.search(url or "")
    return m.group(1) if m else None


def load_display_names(path):
    """Map fragrantica id -> (name, brand) with proper casing/accents.

    fra_perfumes.csv's Name looks like "Le Mâle Pride Collector Jean Paul Gaultierfor men",
    and the URL carries the brand as "Jean-Paul-Gaultier". We strip the gender suffix,
    then find where the brand starts by comparing normalized forms.
    """
    names = {}
    with open(path, encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            fid = fragrantica_id(r["url"])
            parts = r["url"].rstrip("/").split("/")
            if not fid or len(parts) < 2:
                continue
            url_brand = parts[-2].replace("-", " ")
            full = GENDER_SUFFIX_RE.sub("", r["Name"]).strip()
            target = norm(url_brand)
            words = full.split(" ")
            for i in range(1, len(words)):
                if norm(" ".join(words[i:])) == target:
                    names[fid] = (" ".join(words[:i]).strip(), " ".join(words[i:]).strip())
                    break
    return names


def slug_to_title(slug):
    return " ".join(w.capitalize() for w in slug.replace("-", " ").split())


def read_rows(cleaned_path, perfumes_path):
    display = load_display_names(perfumes_path)
    best = {}  # (name, brand) lower -> row; keep the most-rated duplicate
    fallback_names = 0
    with open(cleaned_path, encoding="cp1252", newline="") as f:
        for r in csv.DictReader(f, delimiter=";"):
            fid = fragrantica_id(r["url"])
            if fid in display:
                name, brand = display[fid]
            else:
                name, brand = slug_to_title(r["Perfume"]), slug_to_title(r["Brand"])
                fallback_names += 1

            row = {
                "name": name,
                "brand": brand,
                "release_year": int(r["Year"]) if r["Year"].isdigit() and 1700 <= int(r["Year"]) <= 2100 else None,
                "gender": GENDER_MAP.get(r["Gender"].strip().lower()),
                "top": split_list(r["Top"]),
                "heart": split_list(r["Middle"]),
                "base": split_list(r["Base"]),
                "accords": split_list(",".join(r.get(f"mainaccord{i}", "") for i in range(1, 6))),
                "source_ref": f"fragrantica:{fid}" if fid else None,
                "_rating_count": int(r["Rating Count"]) if r["Rating Count"].isdigit() else 0,
            }
            if not (row["top"] or row["heart"] or row["base"] or row["accords"]):
                continue
            key = (name.lower(), brand.lower())
            if key not in best or row["_rating_count"] > best[key]["_rating_count"]:
                best[key] = row

    rows = list(best.values())
    for row in rows:
        row["doc"] = perfume_document(row["top"], row["heart"], row["base"], row["accords"])
    print(f"usable rows: {len(rows)} | names from slug fallback: {fallback_names}")
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--cleaned", default=DATA_DIR / "fra_cleaned.csv", type=Path)
    ap.add_argument("--perfumes", default=DATA_DIR / "fra_perfumes.csv", type=Path)
    ap.add_argument("--limit", type=int, help="only process the first N usable rows")
    ap.add_argument("--dry-run", action="store_true", help="parse and embed, but don't write to the database")
    ap.add_argument("--reload-all", action="store_true", help="re-upload rows that are already in the database")
    args = ap.parse_args()

    rows = read_rows(args.cleaned, args.perfumes)
    if args.limit:
        rows = rows[: args.limit]

    if args.dry_run:
        for r in rows[:5]:
            print(f"- {r['name']} | {r['brand']} | {r['gender']} | {r['release_year']}\n    {r['doc']}")
        t = time.time()
        vectors = embed_documents([r["doc"] for r in rows])
        print(f"embedded {len(rows)} rows with {MODEL_NAME} in {time.time() - t:.0f}s, dim={vectors.shape[1]}")
        print("dry run: nothing written")
        return

    from dotenv import load_dotenv
    import psycopg

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("DATABASE_URL is not set (see api/.env.example)")

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            load(dsn, rows, reload_all=args.reload_all)
            return
        except psycopg.OperationalError as e:
            print(f"connection problem (attempt {attempt}/{MAX_ATTEMPTS}): {e}".splitlines()[0])
            if attempt == MAX_ATTEMPTS:
                raise
            time.sleep(10 * attempt)


def load(dsn, rows, reload_all=False):
    """Upload rows in binary COPY batches. Resumable: rows already in the DB are skipped."""
    import psycopg
    from pgvector.psycopg import register_vector

    with psycopg.connect(dsn, **CONNECT_KWARGS) as conn:
        register_vector(conn)
        if not reload_all:
            existing = {r[0] for r in conn.execute(
                "select source_ref from public.perfumes where source = %s and embedding is not null", (SOURCE,))}
            rows = [r for r in rows if r["source_ref"] not in existing]
            print(f"already loaded: {len(existing)} | to upload: {len(rows)}")
        if not rows:
            return

        t = time.time()
        vectors = embed_documents([r["doc"] for r in rows])
        print(f"embedded {len(rows)} rows with {MODEL_NAME} in {time.time() - t:.0f}s")

        conn.execute(STAGING_SQL)
        conn.commit()
        with conn.cursor() as cur:
            for i in range(0, len(rows), BATCH):
                with conn.transaction():
                    with cur.copy(f"copy perfume_staging ({', '.join(COLUMNS)}) from stdin with (format binary)") as copy:
                        copy.set_types(COLUMN_TYPES)
                        for r, vec in zip(rows[i : i + BATCH], vectors[i : i + BATCH]):
                            copy.write_row((r["name"], r["brand"], r["release_year"], r["gender"],
                                            r["top"], r["heart"], r["base"], r["accords"],
                                            SOURCE, r["source_ref"], MODEL_NAME, vec))
                    cur.execute(MERGE_SQL)
                print(f"upserted {min(i + BATCH, len(rows))}/{len(rows)}", flush=True)


if __name__ == "__main__":
    main()
