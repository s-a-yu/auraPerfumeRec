-- Aura catalog schema. Run once in the Supabase SQL editor (or psql).
-- Embeddings: BAAI/bge-small-en-v1.5, 384 dims, L2-normalized -> cosine distance.

create extension if not exists vector;

create table if not exists public.perfumes (
  id             bigint generated always as identity primary key,
  name           text        not null,
  brand          text        not null,
  concentration  text,
  release_year   int,
  gender         text check (gender in ('women', 'men', 'unisex')),
  top_notes      text[]      not null default '{}',
  heart_notes    text[]      not null default '{}',
  base_notes     text[]      not null default '{}',
  accords        text[]      not null default '{}',
  -- provenance: where the row came from, so a whole source can be removed with one query
  source         text        not null,          -- e.g. 'fragrantica_kaggle', 'research_agent'
  source_ref     text,                          -- optional pointer (brand page URL, search result URL)
  added_at       timestamptz not null default now(),
  embedding_model text,
  embedding      vector(384)
);

-- One row per (name, brand, concentration), case-insensitive. The loader and the
-- Phase 5 pipeline upsert against this index.
create unique index if not exists perfumes_identity_idx
  on public.perfumes (lower(name), lower(brand), lower(coalesce(concentration, '')));

create index if not exists perfumes_embedding_idx
  on public.perfumes using hnsw (embedding vector_cosine_ops);

create index if not exists perfumes_source_idx on public.perfumes (source);
create index if not exists perfumes_name_idx on public.perfumes (lower(name));

-- Catalog is public read; writes only via the service role (which bypasses RLS).
alter table public.perfumes enable row level security;
drop policy if exists "catalog is readable by everyone" on public.perfumes;
create policy "catalog is readable by everyone"
  on public.perfumes for select
  to anon, authenticated
  using (true);

-- Nearest neighbours by cosine similarity.
create or replace function public.match_perfumes(
  query_embedding vector(384),
  match_count     int      default 10,
  exclude_ids     bigint[] default '{}',
  filter_gender   text     default null       -- 'women' | 'men' | 'unisex'; unisex always included
)
returns table (
  id            bigint,
  name          text,
  brand         text,
  concentration text,
  release_year  int,
  gender        text,
  top_notes     text[],
  heart_notes   text[],
  base_notes    text[],
  accords       text[],
  similarity    float
)
language sql stable
as $$
  select p.id, p.name, p.brand, p.concentration, p.release_year, p.gender,
         p.top_notes, p.heart_notes, p.base_notes, p.accords,
         1 - (p.embedding <=> query_embedding) as similarity
  from public.perfumes p
  where p.embedding is not null
    and not (p.id = any(exclude_ids))
    and (filter_gender is null or p.gender in (filter_gender, 'unisex'))
  order by p.embedding <=> query_embedding
  limit least(match_count, 50);
$$;

-- ---------------------------------------------------------------------------
-- Favorites: one row per (user, perfume). Users come from Supabase Auth.
create table if not exists public.favorites (
  user_id    uuid        not null references auth.users (id) on delete cascade,
  perfume_id bigint      not null references public.perfumes (id) on delete cascade,
  created_at timestamptz not null default now(),
  primary key (user_id, perfume_id)
);

create index if not exists favorites_perfume_idx on public.favorites (perfume_id);

-- The API connects as the database owner (bypasses RLS) and filters by the
-- verified user id itself; these policies protect direct client access.
alter table public.favorites enable row level security;
drop policy if exists "users read own favorites" on public.favorites;
create policy "users read own favorites" on public.favorites
  for select to authenticated using ((select auth.uid()) = user_id);
drop policy if exists "users add own favorites" on public.favorites;
create policy "users add own favorites" on public.favorites
  for insert to authenticated with check ((select auth.uid()) = user_id);
drop policy if exists "users remove own favorites" on public.favorites;
create policy "users remove own favorites" on public.favorites
  for delete to authenticated using ((select auth.uid()) = user_id);
