# SAV-52 synthetic vector-recall experiment (2000 neighbours, 100 later)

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

## fresh

A new migrated database with only the target's two saves.

- saved_item relpages: `0`
- saved_item reltuples: `-1.0`
- hnsw relpages: `2`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `1`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=8.19..8.20 rows=1 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=48)
          Index Cond: (user_id = '4c10ef61-4cd8-492c-b6df-c7acddd15f00'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=8.17..8.18 rows=1 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=24)
        Index Cond: (user_id = '4c10ef61-4cd8-492c-b6df-c7acddd15f00'::uuid)
```

### test query, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=8.82..50.20 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '4c10ef61-4cd8-492c-b6df-c7acddd15f00'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=8.82..50.20 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '4c10ef61-4cd8-492c-b6df-c7acddd15f00'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=8.17..8.18 rows=1 width=64)
  ->  Sort  (cost=8.17..8.18 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=64)
              Index Cond: (user_id = '4c10ef61-4cd8-492c-b6df-c7acddd15f00'::uuid)
              Filter: (status = 'done'::text)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000008.18..10000000008.18 rows=1 width=64)
  ->  Sort  (cost=10000000008.18..10000000008.18 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=64)
              Index Cond: (user_id = '4c10ef61-4cd8-492c-b6df-c7acddd15f00'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

## dead-neighbours

Neighbouring saves of another user inserted and rolled back (dead tuples), no VACUUM or ANALYZE.

- saved_item relpages: `0`
- saved_item reltuples: `-1.0`
- hnsw relpages: `2`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=14.33..14.33 rows=3 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.23 rows=3 width=48)
          Recheck Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0)
                Index Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.07 rows=3 width=24)
```

### test query: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=14.27..14.27 rows=3 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.24 rows=3 width=24)
        Recheck Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
        ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0)
              Index Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=210.74..564.11 rows=3 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=210.74..564.11 rows=3 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=14.25..14.26 rows=1 width=64)
  ->  Sort  (cost=14.25..14.26 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.24 rows=1 width=64)
              Recheck Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
              Filter: (status = 'done'::text)
              ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0)
                    Index Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000016.35..10000000016.35 rows=1 width=64)
  ->  Sort  (cost=10000000016.35..10000000016.35 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..16.34 rows=1 width=64)
              Index Cond: (user_id = 'b098e3c3-99ac-4453-b588-92c0661d4251'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

## dead-neighbours-vacuumed

As dead-neighbours, then VACUUM (what autovacuum does after the rollbacks).

- saved_item relpages: `0`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `1`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=1.17..1.18 rows=1 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Seq Scan on saved_item  (cost=0.00..1.14 rows=1 width=48)
          Filter: (user_id = '7a41e2d4-e6ca-4490-a610-10a77ffe95a4'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=1.15..1.15 rows=1 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  ->  Seq Scan on saved_item  (cost=0.00..1.14 rows=1 width=24)
        Filter: (user_id = '7a41e2d4-e6ca-4490-a610-10a77ffe95a4'::uuid)
```

### test query, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.08..336.22 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '7a41e2d4-e6ca-4490-a610-10a77ffe95a4'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.08..336.22 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '7a41e2d4-e6ca-4490-a610-10a77ffe95a4'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=1.18..1.18 rows=1 width=64)
  ->  Sort  (cost=1.18..1.18 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Seq Scan on saved_item  (cost=0.00..1.17 rows=1 width=64)
              Filter: ((user_id = '7a41e2d4-e6ca-4490-a610-10a77ffe95a4'::uuid) AND (status = 'done'::text))
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000016.17..10000000016.17 rows=1 width=64)
  ->  Sort  (cost=10000000016.17..10000000016.17 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..16.16 rows=1 width=64)
              Index Cond: (user_id = '7a41e2d4-e6ca-4490-a610-10a77ffe95a4'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

## dead-neighbours-analyzed

As dead-neighbours, then ANALYZE.

- saved_item relpages: `55`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=8.30..8.30 rows=1 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=48)
          Index Cond: (user_id = '44fbd925-e621-4ba2-b63f-d87738733633'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '44fbd925-e621-4ba2-b63f-d87738733633'::uuid)
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '44fbd925-e621-4ba2-b63f-d87738733633'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '44fbd925-e621-4ba2-b63f-d87738733633'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=8.28..8.29 rows=1 width=64)
  ->  Sort  (cost=8.28..8.29 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=64)
              Index Cond: (user_id = '44fbd925-e621-4ba2-b63f-d87738733633'::uuid)
              Filter: (status = 'done'::text)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000008.28..10000000008.29 rows=1 width=64)
  ->  Sort  (cost=10000000008.28..10000000008.29 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=64)
              Index Cond: (user_id = '44fbd925-e621-4ba2-b63f-d87738733633'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

## vacuumed-then-more-dead

Dead neighbours, VACUUM (table emptied and truncated), then later neighbours inserted and rolled back.

- saved_item relpages: `0`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `3`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=3.45..3.45 rows=1 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Seq Scan on saved_item  (cost=0.00..3.41 rows=1 width=48)
          Filter: (user_id = 'b7f9410c-f66c-4d6c-8d47-054fb8096d03'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=3.42..3.43 rows=1 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  ->  Seq Scan on saved_item  (cost=0.00..3.42 rows=1 width=24)
        Filter: (user_id = 'b7f9410c-f66c-4d6c-8d47-054fb8096d03'::uuid)
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.25..344.66 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'b7f9410c-f66c-4d6c-8d47-054fb8096d03'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.25..344.66 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'b7f9410c-f66c-4d6c-8d47-054fb8096d03'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=3.51..3.51 rows=1 width=64)
  ->  Sort  (cost=3.51..3.51 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Seq Scan on saved_item  (cost=0.00..3.50 rows=1 width=64)
              Filter: ((user_id = 'b7f9410c-f66c-4d6c-8d47-054fb8096d03'::uuid) AND (status = 'done'::text))
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000008.17..10000000008.18 rows=1 width=64)
  ->  Sort  (cost=10000000008.17..10000000008.18 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=64)
              Index Cond: (user_id = 'b7f9410c-f66c-4d6c-8d47-054fb8096d03'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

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
          Index Cond: (user_id = '5484b3bd-cca3-40d1-ac6e-10f93d3b4de6'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '5484b3bd-cca3-40d1-ac6e-10f93d3b4de6'::uuid)
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '5484b3bd-cca3-40d1-ac6e-10f93d3b4de6'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '5484b3bd-cca3-40d1-ac6e-10f93d3b4de6'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=8.16..8.16 rows=1 width=64)
  ->  Sort  (cost=8.16..8.16 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64)
              Index Cond: (user_id = '5484b3bd-cca3-40d1-ac6e-10f93d3b4de6'::uuid)
              Filter: (status = 'done'::text)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000008.16..10000000008.16 rows=1 width=64)
  ->  Sort  (cost=10000000008.16..10000000008.16 rows=1 width=64)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64)
              Index Cond: (user_id = '5484b3bd-cca3-40d1-ac6e-10f93d3b4de6'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

## live-many-users

Neighbouring saves committed for 400 other users, then ANALYZE.

- saved_item relpages: `55`
- saved_item reltuples: `2000.0`
- hnsw relpages: `83`
- hnsw reltuples: `2000.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2002`
- user_id n_distinct: `-0.20000000298023224`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=20.03..20.04 rows=5 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.86 rows=5 width=53)
          Recheck Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0)
                Index Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.11 rows=5 width=24)
```

### test query: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=19.93..19.94 rows=5 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.87 rows=5 width=24)
        Recheck Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
        ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0)
              Index Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.01 rows=5 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.01 rows=5 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=19.94..19.95 rows=5 width=37)
  ->  Sort  (cost=19.94..19.95 rows=5 width=37)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.88 rows=5 width=37)
              Recheck Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
              Filter: (status = 'done'::text)
              ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0)
                    Index Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000024.45..10000000024.46 rows=5 width=37)
  ->  Sort  (cost=10000000024.45..10000000024.46 rows=5 width=37)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..24.39 rows=5 width=37)
              Index Cond: (user_id = '6574803a-80af-4a03-8695-bf1d87a11175'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```

## live-heavy-users

Neighbouring saves committed for 3 other users, then ANALYZE.

- saved_item relpages: `55`
- saved_item reltuples: `2000.0`
- hnsw relpages: `83`
- hnsw reltuples: `2000.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2002`
- user_id n_distinct: `3.0`

### exact reference: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=8.08..8.08 rows=1 width=24)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=53)
          Index Cond: (user_id = '28af7fd2-5bf0-4adb-a70c-d9abb1ef80d2'::uuid)
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24)
```

### test query: 2 of 2 rows, order matches (all expected rows)

```
Sort  (cost=8.06..8.06 rows=1 width=24)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=24)
        Index Cond: (user_id = '28af7fd2-5bf0-4adb-a70c-d9abb1ef80d2'::uuid)
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.00 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '28af7fd2-5bf0-4adb-a70c-d9abb1ef80d2'::uuid)
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.00 rows=1 width=24)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '28af7fd2-5bf0-4adb-a70c-d9abb1ef80d2'::uuid)
```

### application L0: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=8.06..8.07 rows=1 width=37)
  ->  Sort  (cost=8.06..8.07 rows=1 width=37)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=37)
              Index Cond: (user_id = '28af7fd2-5bf0-4adb-a70c-d9abb1ef80d2'::uuid)
              Filter: (status = 'done'::text)
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

```
Limit  (cost=10000000008.06..10000000008.07 rows=1 width=37)
  ->  Sort  (cost=10000000008.06..10000000008.07 rows=1 width=37)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=37)
              Index Cond: (user_id = '28af7fd2-5bf0-4adb-a70c-d9abb1ef80d2'::uuid)
              Filter: (status = 'done'::text)
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
```
