# SAV-52 synthetic vector-recall experiment

- `generated_at`: `2026-11-29T17:37:13.802574+00:00`
- `git_head`: `582d0ebbc4aeb97749891d00369eb566edc25835`
- `git_changes`: `?? docs/investigations/sav-52-evidence/round-1/`
- `arguments`: `['--scenario', 'vacuumed-in-use-then-more-dead', '--later-neighbours', '40', '--json', 'docs/investigations/sav-52-evidence/round-1/experiment-2000-neighbours-40-later.json']`
- `volumes`: `{'neighbours': 2000, 'later': 40}`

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

- target saves: `2`
- saved_item relpages: `55`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=8.18..8.18 rows=1 width=24) (actual time=0.010..0.011 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=5
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.14 rows=1 width=48) (actual time=0.002..0.003 rows=2 loops=1)
          Index Cond: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
          Buffers: shared hit=2
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.003..0.004 rows=2 loops=1)
        Buffers: shared hit=2
Planning:
  Buffers: shared hit=17
Planning Time: 0.058 ms
Execution Time: 0.018 ms
```

### test query: 1 of 2 rows, order differs (MISSING ROWS)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (1): `238db9a9-b27e-43f6-9688-11cdb0bef83b`
- missing (1): `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.041..0.041 rows=1 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
  Buffers: shared hit=96
Planning:
  Buffers: shared hit=3
Planning Time: 0.017 ms
Execution Time: 0.045 ms
```

### test query, HNSW forced: 1 of 2 rows, order differs (MISSING ROWS)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (1): `238db9a9-b27e-43f6-9688-11cdb0bef83b`
- missing (1): `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.045..0.045 rows=1 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
  Buffers: shared hit=96
Planning:
  Buffers: shared hit=3
Planning Time: 0.043 ms
Execution Time: 0.049 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.042..0.045 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
  Buffers: shared hit=100
Planning:
  Buffers: shared hit=3
Planning Time: 0.020 ms
Execution Time: 0.049 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=8.18..8.18 rows=1 width=32) (actual time=0.020..0.021 rows=2 loops=1)
  Buffers: shared hit=8
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.14 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
          Index Cond: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
          Filter: (status = 'done'::text)
          Buffers: shared hit=2
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.020..0.020 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=8
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.003..0.004 rows=2 loops=1)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=21
Planning Time: 0.043 ms
Execution Time: 0.026 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.status 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID AND saved_item.status = $2::VARCHAR ORDER BY (saved_item.embedding <=> $3) ASC NULLS LAST, saved_item.saved_at DESC, saved_item.id ASC 
 LIMIT $4::INTEGER
```

Plan:

```
Limit  (cost=8.16..8.16 rows=1 width=64) (actual time=0.006..0.006 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=8.16..8.16 rows=1 width=64) (actual time=0.005..0.006 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64) (actual time=0.003..0.003 rows=2 loops=1)
              Index Cond: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.027 ms
Execution Time: 0.010 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- returned (2): `238db9a9-b27e-43f6-9688-11cdb0bef83b`, `5704b825-e95e-4955-bd46-72d47dc81e10`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.status 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID AND saved_item.status = $2::VARCHAR ORDER BY (saved_item.embedding <=> $3) ASC NULLS LAST, saved_item.saved_at DESC, saved_item.id ASC 
 LIMIT $4::INTEGER
```

Plan:

```
Limit  (cost=10000000008.16..10000000008.16 rows=1 width=64) (actual time=44.940..44.940 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=10000000008.16..10000000008.16 rows=1 width=64) (actual time=0.033..0.034 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64) (actual time=0.020..0.021 rows=2 loops=1)
              Index Cond: (user_id = '14949139-cd7e-41a0-b3ce-11498e8b5f9c'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.070 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.243 ms, Inlining 3.808 ms, Optimization 25.680 ms, Emission 15.416 ms, Total 45.148 ms
Execution Time: 45.207 ms
```
