# SAV-52 synthetic vector-recall experiment (2000 neighbours, 40 later)

## Settings

- `server_version`: `16.16 (Debian 16.16-1.pgdg12+1)`
- `hnsw.ef_search`: `40`
- `hnsw.iterative_scan`: `off`
- `hnsw.max_scan_tuples`: `20000`
- `random_page_cost`: `4`
- `work_mem`: `4MB`
- `autovacuum`: `on`
- `autovacuum_naptime`: `1min`
- `pgvector`: `0.8.7`
- `ix_saved_item_embedding`: `CREATE INDEX ix_saved_item_embedding ON public.saved_item USING hnsw (embedding vector_cosine_ops); defaults (m=16, ef_construction=64)`

## vacuumed-in-use-then-more-dead

Dead neighbours, VACUUM while another transaction holds a lock on the table (empty pages kept), then later neighbours inserted and rolled back.

- saved_item relpages: `55`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=8.18..8.18 rows=1 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.14 rows=1 width=48)
          Index Cond: (user_id = 'cc6b1e79-c66e-479b-959d-b22e63f6ba03'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 1 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'cc6b1e79-c66e-479b-959d-b22e63f6ba03'::uuid)
```

### test query, HNSW forced: 1 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'cc6b1e79-c66e-479b-959d-b22e63f6ba03'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'cc6b1e79-c66e-479b-959d-b22e63f6ba03'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=8.16..8.16 rows=1 width=64)
  ->  Sort  (cost=8.16..8.16 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64)
              Index Cond: (user_id = 'cc6b1e79-c66e-479b-959d-b22e63f6ba03'::uuid)
              Filter: (status = 'done'::text)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000008.16..10000000008.16 rows=1 width=64)
  ->  Sort  (cost=10000000008.16..10000000008.16 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64)
              Index Cond: (user_id = 'cc6b1e79-c66e-479b-959d-b22e63f6ba03'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```
