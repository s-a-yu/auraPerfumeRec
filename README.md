# Aura - AI-Powered Perfume Recommendation System

a full-stack app that helps you discover fragrances based on your scent preferences. pick the notes you love, and get personalized perfume recommendations from a catalog of ~24,000 fragrances.

## how it works

select fragrance notes you like (vanilla, musk, rose, citrus, etc.) and aura finds perfumes that match.

### 1. instant recommendations (vector search)
- every perfume's top, heart and base notes plus its main accords are embedded with `BAAI/bge-small-en-v1.5` (384 dims)
- your selected notes are embedded the same way and matched by cosine similarity in Postgres (Supabase + pgvector, HNSW index)
- ~70 ms per query, optional gender filter (unisex is always included)

### 2. deep web research (AI-powered)
- uses pydantic_ai agents to search the web in real time for perfumes beyond the catalog
- takes 30-60 seconds (background task with progress bar)
- requires a free API key (groq recommended)
- will be replaced by a conversational agent in phase 2 (see roadmap)

sign in to save recommendations to your favorites.

## quick start

```bash
./start_all.sh
```

then open http://localhost:3000. see [START_GUIDE.md](START_GUIDE.md) for first-time setup (supabase, env files, loading the catalog).

## tech stack

| layer | tech |
|-------|------|
| frontend | react 18, react router, bootstrap 5, supabase-js |
| api | python, fastapi, psycopg 3 |
| database | supabase postgres + pgvector |
| auth | supabase auth (tokens verified in the api via JWKS) |
| embeddings | fastembed (ONNX) running `BAAI/bge-small-en-v1.5` locally |
| deep research | python, flask, pydantic_ai, groq/gemini |

## architecture

```
┌──────────────────┐   /recommend, /favorites   ┌──────────────────┐        ┌──────────────────────┐
│    React App     │ ─────────────────────────▶ │     FastAPI      │ ─────▶ │  Supabase Postgres   │
│   (port 3000)    │   Bearer <supabase token>  │   (port 8000)    │        │  perfumes + pgvector │
└───┬──────────┬───┘                            │  bge-small embed │        │  favorites (RLS)     │
    │          │                                └──────────────────┘        └──────────────────────┘
    │          │ sign up / log in                                                     ▲
    │          └──────────────────────────────▶  Supabase Auth  ──────────────────────┘
    │ /api/research/*
    ▼
┌──────────────────┐
│  Deep Research   │  (flask + pydantic_ai, until phase 2)
│   (port 5001)    │
└──────────────────┘
```

## api endpoints (FastAPI, port 8000)

interactive docs at http://localhost:8000/docs.

| method | path | auth | description |
|--------|------|------|-------------|
| GET | `/health` | - | checks the database connection |
| GET | `/recommend?notes=vanilla,musk&n=5&gender=women` | - | vector-search recommendations |
| GET | `/perfumes/search?q=baccarat` | - | find perfumes by name or brand |
| GET | `/favorites` | ✓ | your saved perfumes |
| POST | `/favorites` `{"perfume_id": 123}` | ✓ | save a perfume |
| DELETE | `/favorites/{perfume_id}` | ✓ | remove a perfume |

## project structure

```
perfumeRec/
├── api/                    # fastapi backend
│   ├── app/                # routes, auth, db pool, embeddings
│   ├── db/schema.sql       # tables, indexes, RLS, match_perfumes()
│   ├── scripts/            # catalog loader
│   ├── tests/
│   └── data/               # raw datasets (gitignored)
├── my-app/                 # react frontend
├── deepResearch/           # pydantic_ai web research agents
├── start_all.sh / stop_all.sh
├── START_GUIDE.md
└── README.md
```

## running tests

```bash
npm test        # or: cd api && .venv/bin/python -m pytest -q
```

## roadmap

- [x] **phase 1:** pgvector catalog, embeddings, fastapi backend, supabase auth + favorites
- [ ] **phase 2:** conversational agent (pydantic-ai + groq) that asks about scents, moods and occasions and explains each pick
- [ ] **phase 3:** deploy (vercel + render), rate limiting, email confirmation with custom smtp, turnstile captcha
- [ ] **phase 4:** evals (promptfoo/pytest), langfuse tracing, thumbs up/down feedback
- [ ] **phase 5:** weekly pipeline that adds new launches from search results and official brand pages

## data and attribution

the seed catalog comes from the **[Fragrantica.com Fragrance Dataset](https://www.kaggle.com/datasets/olgagmiufana1/fragrantica-com-fragrance-dataset)** by Olga G., licensed under **[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/)**.

- only factual fields are stored (name, brand, year, gender, notes, accords); descriptions, ratings and perfumers are not
- names come from the dataset's display-name file; notes and accords are unchanged apart from deduplication
- every row carries `source = 'fragrantica_kaggle'`, so the whole set can be removed with one query
- because of the non-commercial term, aura is free and has no ads or paid features while this data is in the catalog. any database built from it is shared under the same license.

the raw dataset is not redistributed in this repo; download it from kaggle into `api/data/` to rebuild the catalog.
