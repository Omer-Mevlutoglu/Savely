# SAV-52 synthetic vector-recall experiment

- `generated_at`: `2026-11-29T17:36:48.487520+00:00`
- `git_head`: `582d0ebbc4aeb97749891d00369eb566edc25835`
- `git_changes`: `?? docs/investigations/sav-52-evidence/round-1/`
- `arguments`: `['--json', 'docs/investigations/sav-52-evidence/round-1/experiment-2000-neighbours-100-later.json']`
- `volumes`: `{'neighbours': 2000, 'later': 100}`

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

- target saves: `2`
- saved_item relpages: `0`
- saved_item reltuples: `-1.0`
- hnsw relpages: `2`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `1`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=8.19..8.20 rows=1 width=24) (actual time=0.008..0.008 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=5
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=48) (actual time=0.001..0.002 rows=2 loops=1)
          Index Cond: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
          Buffers: shared hit=2
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.002..0.003 rows=2 loops=1)
        Buffers: shared hit=2
Planning:
  Buffers: shared hit=15
Planning Time: 0.031 ms
Execution Time: 0.013 ms
```

### test query: 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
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
Sort  (cost=8.17..8.18 rows=1 width=56) (actual time=0.003..0.003 rows=2 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=2
  ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
        Index Cond: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
        Buffers: shared hit=2
Planning:
  Buffers: shared hit=3
Planning Time: 0.019 ms
Execution Time: 0.007 ms
```

### test query, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=8.82..50.20 rows=1 width=56) (actual time=0.004..0.004 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
  Buffers: shared hit=6
Planning:
  Buffers: shared hit=3
Planning Time: 0.018 ms
Execution Time: 0.008 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=8.82..50.20 rows=1 width=56) (actual time=0.004..0.005 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
  Buffers: shared hit=6
Planning:
  Buffers: shared hit=3
Planning Time: 0.018 ms
Execution Time: 0.008 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=8.20..8.20 rows=1 width=32) (actual time=0.009..0.009 rows=2 loops=1)
  Buffers: shared hit=8
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=56) (actual time=0.001..0.002 rows=2 loops=1)
          Index Cond: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
          Filter: (status = 'done'::text)
          Buffers: shared hit=2
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.008..0.008 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=8
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=17
Planning Time: 0.037 ms
Execution Time: 0.013 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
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
Limit  (cost=8.17..8.18 rows=1 width=64) (actual time=0.004..0.005 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=8.17..8.18 rows=1 width=64) (actual time=0.004..0.004 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=64) (actual time=0.002..0.002 rows=2 loops=1)
              Index Cond: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.026 ms
Execution Time: 0.009 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
- returned (2): `4541c32f-13ab-433d-aa6c-00517bd73e08`, `09ef030c-ed63-4874-9a5b-4bdb17621e58`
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
Limit  (cost=10000000008.18..10000000008.18 rows=1 width=64) (actual time=43.103..43.104 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=10000000008.18..10000000008.18 rows=1 width=64) (actual time=0.019..0.019 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=64) (actual time=0.011..0.012 rows=2 loops=1)
              Index Cond: (user_id = '138a3b80-fc82-42ce-9a38-614a8975e354'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.077 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.212 ms, Inlining 3.550 ms, Optimization 24.597 ms, Emission 14.937 ms, Total 43.297 ms
Execution Time: 43.338 ms
```

## dead-neighbours

Neighbouring saves of another user inserted and rolled back (dead tuples), no VACUUM or ANALYZE.

- target saves: `2`
- saved_item relpages: `0`
- saved_item reltuples: `-1.0`
- hnsw relpages: `2`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=14.33..14.33 rows=3 width=24) (actual time=0.007..0.007 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=6
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.23 rows=3 width=48) (actual time=0.002..0.003 rows=2 loops=1)
          Recheck Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
          Heap Blocks: exact=1
          Buffers: shared hit=3
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0) (actual time=0.001..0.001 rows=2 loops=1)
                Index Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
                Buffers: shared hit=2
  ->  CTE Scan on own  (cost=0.00..0.07 rows=3 width=24) (actual time=0.003..0.004 rows=2 loops=1)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=15
Planning Time: 0.025 ms
Execution Time: 0.012 ms
```

### test query: 2 of 2 rows, order matches (all expected rows)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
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
Sort  (cost=14.27..14.27 rows=3 width=56) (actual time=0.003..0.003 rows=2 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=3
  ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.24 rows=3 width=56) (actual time=0.002..0.002 rows=2 loops=1)
        Recheck Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
        Heap Blocks: exact=1
        Buffers: shared hit=3
        ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0) (actual time=0.001..0.001 rows=2 loops=1)
              Index Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=3
Planning Time: 0.017 ms
Execution Time: 0.007 ms
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (0): none
- missing (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=210.74..564.11 rows=3 width=56) (actual time=0.044..0.044 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
  Buffers: shared hit=202
Planning:
  Buffers: shared hit=3
Planning Time: 0.015 ms
Execution Time: 0.048 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=210.74..564.11 rows=3 width=56) (actual time=2.051..2.091 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
  Buffers: shared hit=5998
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 2.094 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=14.27..14.28 rows=1 width=32) (actual time=0.008..0.008 rows=2 loops=1)
  Buffers: shared hit=9
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.24 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
          Recheck Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
          Filter: (status = 'done'::text)
          Heap Blocks: exact=1
          Buffers: shared hit=3
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0) (actual time=0.001..0.001 rows=2 loops=1)
                Index Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
                Buffers: shared hit=2
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.007..0.007 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=9
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=17
Planning Time: 0.031 ms
Execution Time: 0.012 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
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
Limit  (cost=14.25..14.26 rows=1 width=64) (actual time=0.003..0.003 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=14.25..14.26 rows=1 width=64) (actual time=0.003..0.003 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Bitmap Heap Scan on saved_item  (cost=4.30..14.24 rows=1 width=64) (actual time=0.001..0.002 rows=2 loops=1)
              Recheck Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
              Filter: (status = 'done'::text)
              Heap Blocks: exact=1
              Buffers: shared hit=3
              ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.30 rows=3 width=0) (actual time=0.001..0.001 rows=2 loops=1)
                    Index Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
                    Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.021 ms
Execution Time: 0.006 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
- returned (2): `87411025-8701-4784-9c6d-cf63b05891b0`, `0d472bae-4ea5-4f32-8043-35d15e670d3d`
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
Limit  (cost=10000000016.35..10000000016.35 rows=1 width=64) (actual time=42.252..42.253 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=10000000016.35..10000000016.35 rows=1 width=64) (actual time=0.018..0.019 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..16.34 rows=1 width=64) (actual time=0.011..0.012 rows=2 loops=1)
              Index Cond: (user_id = 'be1b81f0-c5a2-4ed5-8456-885fa1e67222'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.048 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.194 ms, Inlining 3.222 ms, Optimization 24.433 ms, Emission 14.579 ms, Total 42.428 ms
Execution Time: 42.462 ms
```

## dead-neighbours-vacuumed

As dead-neighbours, then VACUUM (what autovacuum does after the rollbacks).

- target saves: `2`
- saved_item relpages: `0`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `1`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=1.17..1.18 rows=1 width=24) (actual time=0.006..0.006 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=4
  CTE own
    ->  Seq Scan on saved_item  (cost=0.00..1.14 rows=1 width=48) (actual time=0.001..0.001 rows=2 loops=1)
          Filter: (user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid)
          Buffers: shared hit=1
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.002..0.002 rows=2 loops=1)
        Buffers: shared hit=1
Planning:
  Buffers: shared hit=15
Planning Time: 0.027 ms
Execution Time: 0.010 ms
```

### test query: 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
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
Sort  (cost=1.15..1.15 rows=1 width=56) (actual time=0.003..0.003 rows=2 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=1
  ->  Seq Scan on saved_item  (cost=0.00..1.14 rows=1 width=56) (actual time=0.001..0.002 rows=2 loops=1)
        Filter: (user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid)
        Buffers: shared hit=1
Planning:
  Buffers: shared hit=3
Planning Time: 0.018 ms
Execution Time: 0.006 ms
```

### test query, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.08..336.22 rows=1 width=56) (actual time=0.003..0.003 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid)
  Buffers: shared hit=6
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 0.007 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.08..336.22 rows=1 width=56) (actual time=0.002..0.003 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid)
  Buffers: shared hit=6
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 0.006 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=1.20..1.20 rows=1 width=32) (actual time=0.010..0.010 rows=2 loops=1)
  Buffers: shared hit=7
  CTE own
    ->  Seq Scan on saved_item  (cost=0.00..1.17 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
          Filter: ((user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid) AND (status = 'done'::text))
          Buffers: shared hit=1
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.009..0.009 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=7
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=1
Planning:
  Buffers: shared hit=17
Planning Time: 0.049 ms
Execution Time: 0.015 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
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
Limit  (cost=1.18..1.18 rows=1 width=64) (actual time=0.003..0.003 rows=2 loops=1)
  Buffers: shared hit=1
  ->  Sort  (cost=1.18..1.18 rows=1 width=64) (actual time=0.003..0.003 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=1
        ->  Seq Scan on saved_item  (cost=0.00..1.17 rows=1 width=64) (actual time=0.001..0.002 rows=2 loops=1)
              Filter: ((user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid) AND (status = 'done'::text))
              Buffers: shared hit=1
Planning:
  Buffers: shared hit=2
Planning Time: 0.019 ms
Execution Time: 0.006 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
- returned (2): `5e21af9b-4340-4a8d-811d-c9f110fa2073`, `e7e7e066-96f1-4bf7-9455-74b91ff3ca8f`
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
Limit  (cost=10000000016.17..10000000016.17 rows=1 width=64) (actual time=43.073..43.073 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=10000000016.17..10000000016.17 rows=1 width=64) (actual time=0.028..0.029 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..16.16 rows=1 width=64) (actual time=0.017..0.018 rows=2 loops=1)
              Index Cond: (user_id = 'bc34f5e1-8775-4116-a499-455a7a804a7c'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.059 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.196 ms, Inlining 3.339 ms, Optimization 24.530 ms, Emission 15.173 ms, Total 43.239 ms
Execution Time: 43.289 ms
```

## dead-neighbours-analyzed

As dead-neighbours, then ANALYZE.

- target saves: `2`
- saved_item relpages: `55`
- saved_item reltuples: `0.0`
- hnsw relpages: `84`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=8.30..8.30 rows=1 width=24) (actual time=0.008..0.008 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=6
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=48) (actual time=0.002..0.002 rows=2 loops=1)
          Index Cond: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
          Buffers: shared hit=3
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.003..0.003 rows=2 loops=1)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=17
Planning Time: 0.029 ms
Execution Time: 0.012 ms
```

### test query: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (0): none
- missing (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.047..0.047 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
  Buffers: shared hit=196
Planning:
  Buffers: shared hit=3
Planning Time: 0.013 ms
Execution Time: 0.050 ms
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (0): none
- missing (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.044..0.044 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
  Buffers: shared hit=196
Planning:
  Buffers: shared hit=3
Planning Time: 0.015 ms
Execution Time: 0.047 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=2.231..2.272 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
  Buffers: shared hit=5994
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 2.275 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=8.30..8.31 rows=1 width=32) (actual time=0.010..0.011 rows=2 loops=1)
  Buffers: shared hit=9
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
          Index Cond: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
          Filter: (status = 'done'::text)
          Buffers: shared hit=3
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.010..0.010 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=9
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=21
Planning Time: 0.036 ms
Execution Time: 0.015 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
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
Limit  (cost=8.28..8.29 rows=1 width=64) (actual time=0.004..0.005 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=8.28..8.29 rows=1 width=64) (actual time=0.004..0.004 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=64) (actual time=0.002..0.003 rows=2 loops=1)
              Index Cond: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.022 ms
Execution Time: 0.009 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
- returned (2): `65f3f84f-6954-41a8-96ae-0b3fe66eb030`, `a0b598d7-75c2-442e-8f95-748d106c54f6`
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
Limit  (cost=10000000008.28..10000000008.29 rows=1 width=64) (actual time=42.204..42.205 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=10000000008.28..10000000008.29 rows=1 width=64) (actual time=0.019..0.019 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.25..8.27 rows=1 width=64) (actual time=0.012..0.013 rows=2 loops=1)
              Index Cond: (user_id = 'cc037a32-4b68-4f21-ac00-0b51132fa8cd'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.061 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.195 ms, Inlining 3.225 ms, Optimization 24.371 ms, Emission 14.590 ms, Total 42.381 ms
Execution Time: 42.416 ms
```

## vacuumed-then-more-dead

Dead neighbours, VACUUM (table emptied and truncated), then later neighbours inserted and rolled back.

- target saves: `2`
- saved_item relpages: `0`
- saved_item reltuples: `0.0`
- hnsw relpages: `83`
- hnsw reltuples: `0.0`
- saved_item blocks on disk: `3`
- visible rows (incl. target): `2`
- user_id n_distinct: `None`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=3.45..3.45 rows=1 width=24) (actual time=0.008..0.008 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=6
  CTE own
    ->  Seq Scan on saved_item  (cost=0.00..3.41 rows=1 width=48) (actual time=0.002..0.002 rows=2 loops=1)
          Filter: (user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid)
          Buffers: shared hit=3
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.003..0.004 rows=2 loops=1)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=15
Planning Time: 0.025 ms
Execution Time: 0.012 ms
```

### test query: 2 of 2 rows, order matches (all expected rows)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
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
Sort  (cost=3.42..3.43 rows=1 width=56) (actual time=0.003..0.004 rows=2 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=3
  ->  Seq Scan on saved_item  (cost=0.00..3.42 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
        Filter: (user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 0.006 ms
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (0): none
- missing (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.25..344.66 rows=1 width=56) (actual time=0.032..0.032 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid)
  Buffers: shared hit=137
Planning:
  Buffers: shared hit=3
Planning Time: 0.019 ms
Execution Time: 0.036 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=332.25..344.66 rows=1 width=56) (actual time=0.078..0.078 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid)
  Buffers: shared hit=278
Planning:
  Buffers: shared hit=3
Planning Time: 0.019 ms
Execution Time: 0.081 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=3.53..3.53 rows=1 width=32) (actual time=0.009..0.009 rows=2 loops=1)
  Buffers: shared hit=9
  CTE own
    ->  Seq Scan on saved_item  (cost=0.00..3.50 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
          Filter: ((user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid) AND (status = 'done'::text))
          Buffers: shared hit=3
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.008..0.008 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=9
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.003..0.003 rows=2 loops=1)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=17
Planning Time: 0.034 ms
Execution Time: 0.013 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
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
Limit  (cost=3.51..3.51 rows=1 width=64) (actual time=0.005..0.005 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=3.51..3.51 rows=1 width=64) (actual time=0.005..0.005 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Seq Scan on saved_item  (cost=0.00..3.50 rows=1 width=64) (actual time=0.003..0.003 rows=2 loops=1)
              Filter: ((user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid) AND (status = 'done'::text))
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.025 ms
Execution Time: 0.009 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
- returned (2): `b12c265f-caf8-474a-8344-1f8b1bc4d9dd`, `39d99e43-6345-4d3c-b282-41bb2240bd76`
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
Limit  (cost=10000000008.17..10000000008.18 rows=1 width=64) (actual time=42.169..42.169 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=10000000008.17..10000000008.18 rows=1 width=64) (actual time=0.017..0.017 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.14..8.16 rows=1 width=64) (actual time=0.009..0.010 rows=2 loops=1)
              Index Cond: (user_id = '029b4ca4-c3c0-4ab8-bf46-f0ed4a780d77'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.051 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.201 ms, Inlining 3.144 ms, Optimization 24.444 ms, Emission 14.565 ms, Total 42.353 ms
Execution Time: 42.387 ms
```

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

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=8.18..8.18 rows=1 width=24) (actual time=0.007..0.007 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=5
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.14 rows=1 width=48) (actual time=0.001..0.002 rows=2 loops=1)
          Index Cond: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
          Buffers: shared hit=2
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.002..0.003 rows=2 loops=1)
        Buffers: shared hit=2
Planning:
  Buffers: shared hit=17
Planning Time: 0.031 ms
Execution Time: 0.012 ms
```

### test query: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (0): none
- missing (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.036..0.036 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
  Buffers: shared hit=141
Planning:
  Buffers: shared hit=3
Planning Time: 0.013 ms
Execution Time: 0.038 ms
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (0): none
- missing (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.043..0.043 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
  Buffers: shared hit=141
Planning:
  Buffers: shared hit=3
Planning Time: 0.015 ms
Execution Time: 0.046 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=4.01..8.02 rows=1 width=56) (actual time=0.078..0.079 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
  Buffers: shared hit=283
Planning:
  Buffers: shared hit=3
Planning Time: 0.012 ms
Execution Time: 0.081 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=8.18..8.18 rows=1 width=32) (actual time=0.010..0.011 rows=2 loops=1)
  Buffers: shared hit=8
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.14 rows=1 width=56) (actual time=0.002..0.002 rows=2 loops=1)
          Index Cond: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
          Filter: (status = 'done'::text)
          Buffers: shared hit=2
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.010..0.010 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=8
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=21
Planning Time: 0.036 ms
Execution Time: 0.016 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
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
  ->  Sort  (cost=8.16..8.16 rows=1 width=64) (actual time=0.006..0.006 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64) (actual time=0.003..0.004 rows=2 loops=1)
              Index Cond: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.031 ms
Execution Time: 0.012 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
- returned (2): `a403a2a7-95a5-4e75-ae11-4758133e5ab1`, `0526e485-d29f-4cdc-b63e-4ad46c0b3dc1`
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
Limit  (cost=10000000008.16..10000000008.16 rows=1 width=64) (actual time=43.043..43.043 rows=2 loops=1)
  Buffers: shared hit=2
  ->  Sort  (cost=10000000008.16..10000000008.16 rows=1 width=64) (actual time=0.026..0.026 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=2
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.12..8.15 rows=1 width=64) (actual time=0.015..0.016 rows=2 loops=1)
              Index Cond: (user_id = '55838119-0878-4c42-9907-4f589b7c9c18'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.059 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.218 ms, Inlining 3.464 ms, Optimization 24.370 ms, Emission 15.182 ms, Total 43.234 ms
Execution Time: 43.285 ms
```

## live-many-users

Neighbouring saves committed for 400 other users, then ANALYZE.

- target saves: `2`
- saved_item relpages: `55`
- saved_item reltuples: `2000.0`
- hnsw relpages: `83`
- hnsw reltuples: `2000.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2002`
- user_id n_distinct: `-0.20000000298023224`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=20.03..20.04 rows=5 width=24) (actual time=0.008..0.008 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=6
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.86 rows=5 width=53) (actual time=0.002..0.003 rows=2 loops=1)
          Recheck Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
          Heap Blocks: exact=1
          Buffers: shared hit=3
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0) (actual time=0.001..0.001 rows=2 loops=1)
                Index Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
                Buffers: shared hit=2
  ->  CTE Scan on own  (cost=0.00..0.11 rows=5 width=24) (actual time=0.003..0.004 rows=2 loops=1)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=18
Planning Time: 0.031 ms
Execution Time: 0.012 ms
```

### test query: 2 of 2 rows, order matches (all expected rows)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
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
Sort  (cost=19.93..19.94 rows=5 width=61) (actual time=0.003..0.003 rows=2 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=3
  ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.87 rows=5 width=61) (actual time=0.002..0.002 rows=2 loops=1)
        Recheck Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
        Heap Blocks: exact=1
        Buffers: shared hit=3
        ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0) (actual time=0.001..0.001 rows=2 loops=1)
              Index Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
              Buffers: shared hit=2
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 0.006 ms
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (0): none
- missing (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.01 rows=5 width=61) (actual time=0.055..0.055 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
  Rows Removed by Filter: 40
  Buffers: shared hit=196
Planning:
  Buffers: shared hit=3
Planning Time: 0.018 ms
Execution Time: 0.059 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.01 rows=5 width=61) (actual time=2.104..2.146 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
  Rows Removed by Filter: 2000
  Buffers: shared hit=5992
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 2.149 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=20.04..20.05 rows=5 width=32) (actual time=0.007..0.008 rows=2 loops=1)
  Buffers: shared hit=9
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.87 rows=5 width=61) (actual time=0.002..0.002 rows=2 loops=1)
          Recheck Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
          Filter: (status = 'done'::text)
          Heap Blocks: exact=1
          Buffers: shared hit=3
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0) (actual time=0.001..0.001 rows=2 loops=1)
                Index Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
                Buffers: shared hit=2
  ->  Sort  (cost=0.17..0.18 rows=5 width=32) (actual time=0.007..0.007 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=9
        ->  CTE Scan on own  (cost=0.00..0.11 rows=5 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=23
Planning Time: 0.040 ms
Execution Time: 0.012 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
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
Limit  (cost=19.94..19.95 rows=5 width=37) (actual time=0.003..0.004 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=19.94..19.95 rows=5 width=37) (actual time=0.003..0.003 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Bitmap Heap Scan on saved_item  (cost=4.32..19.88 rows=5 width=37) (actual time=0.002..0.002 rows=2 loops=1)
              Recheck Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
              Filter: (status = 'done'::text)
              Heap Blocks: exact=1
              Buffers: shared hit=3
              ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..4.31 rows=5 width=0) (actual time=0.001..0.001 rows=2 loops=1)
                    Index Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
                    Buffers: shared hit=2
Planning:
  Buffers: shared hit=2
Planning Time: 0.020 ms
Execution Time: 0.007 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
- returned (2): `52fa85b7-3e15-4468-ac73-ea3c301f3833`, `5c32c2be-501c-4bcd-8dd1-c92a63b5a310`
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
Limit  (cost=10000000024.45..10000000024.46 rows=5 width=37) (actual time=42.447..42.447 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=10000000024.45..10000000024.46 rows=5 width=37) (actual time=0.020..0.020 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..24.39 rows=5 width=37) (actual time=0.012..0.013 rows=2 loops=1)
              Index Cond: (user_id = 'd6cbea1a-d4af-4477-b62b-466ef8e410aa'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.052 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.191 ms, Inlining 3.230 ms, Optimization 24.539 ms, Emission 14.658 ms, Total 42.617 ms
Execution Time: 42.655 ms
```

## live-heavy-users

Neighbouring saves committed for 3 other users, then ANALYZE.

- target saves: `2`
- saved_item relpages: `55`
- saved_item reltuples: `2000.0`
- hnsw relpages: `83`
- hnsw reltuples: `2000.0`
- saved_item blocks on disk: `55`
- visible rows (incl. target): `2002`
- user_id n_distinct: `3.0`

### exact reference (test order): 2 of 2 rows, order matches (all expected rows)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=8.08..8.08 rows=1 width=24) (actual time=0.007..0.007 rows=2 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=6
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.04 rows=1 width=53) (actual time=0.002..0.002 rows=2 loops=1)
          Index Cond: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
          Buffers: shared hit=3
  ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=24) (actual time=0.002..0.003 rows=2 loops=1)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=18
Planning Time: 0.033 ms
Execution Time: 0.011 ms
```

### test query: 2 of 2 rows, order matches (all expected rows)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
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
Sort  (cost=8.06..8.06 rows=1 width=61) (actual time=0.003..0.003 rows=2 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 25kB
  Buffers: shared hit=3
  ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=61) (actual time=0.001..0.002 rows=2 loops=1)
        Index Cond: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
        Buffers: shared hit=3
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 0.005 ms
```

### test query, HNSW forced: 0 of 2 rows, order differs (MISSING ROWS)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (0): none
- missing (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.00 rows=1 width=61) (actual time=0.046..0.046 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
  Rows Removed by Filter: 40
  Buffers: shared hit=206
Planning:
  Buffers: shared hit=3
Planning Time: 0.016 ms
Execution Time: 0.050 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 2 of 2 rows, order matches (all expected rows)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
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
Index Scan using ix_saved_item_embedding on saved_item  (cost=76.97..592.00 rows=1 width=61) (actual time=2.072..2.114 rows=2 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
  Rows Removed by Filter: 2000
  Buffers: shared hit=6002
Planning:
  Buffers: shared hit=3
Planning Time: 0.017 ms
Execution Time: 2.117 ms
```

### exact reference (application order, top 20): 2 of 2 rows, order matches (all expected rows)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=8.08..8.08 rows=1 width=32) (actual time=0.010..0.010 rows=2 loops=1)
  Buffers: shared hit=9
  CTE own
    ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=61) (actual time=0.002..0.002 rows=2 loops=1)
          Index Cond: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
          Filter: (status = 'done'::text)
          Buffers: shared hit=3
  ->  Sort  (cost=0.03..0.04 rows=1 width=32) (actual time=0.008..0.008 rows=2 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=9
        ->  CTE Scan on own  (cost=0.00..0.02 rows=1 width=32) (actual time=0.002..0.003 rows=2 loops=1)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=23
Planning Time: 0.042 ms
Execution Time: 0.014 ms
```

### application L0: 2 of 2 rows, order matches (all expected rows)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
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
Limit  (cost=8.06..8.06 rows=1 width=37) (actual time=0.004..0.004 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=8.06..8.06 rows=1 width=37) (actual time=0.003..0.004 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=37) (actual time=0.002..0.002 rows=2 loops=1)
              Index Cond: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.021 ms
Execution Time: 0.007 ms
```

### application L0, HNSW forced: 2 of 2 rows, order matches (all expected rows)

- expected (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
- returned (2): `504b8b80-1578-4efe-a17a-dd27352d8fb9`, `90cde484-7da4-46f7-ab04-b7941456e9a2`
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
Limit  (cost=10000000008.06..10000000008.06 rows=1 width=37) (actual time=44.695..44.695 rows=2 loops=1)
  Buffers: shared hit=3
  ->  Sort  (cost=10000000008.06..10000000008.06 rows=1 width=37) (actual time=0.029..0.029 rows=2 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: quicksort  Memory: 25kB
        Buffers: shared hit=3
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.28..8.05 rows=1 width=37) (actual time=0.017..0.018 rows=2 loops=1)
              Index Cond: (user_id = 'd503414b-3cc3-4250-86a7-b2153af200b8'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=3
Planning:
  Buffers: shared hit=2
Planning Time: 0.075 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.269 ms, Inlining 3.655 ms, Optimization 25.945 ms, Emission 15.064 ms, Total 44.934 ms
Execution Time: 44.986 ms
```

## scale-live-many-users

20000 neighbouring saves committed for 400 other users, and 600 committed target saves spread over 4 axes, then ANALYZE.

- target saves: `600`
- saved_item relpages: `557`
- saved_item reltuples: `20600.0`
- hnsw relpages: `841`
- hnsw reltuples: `20600.0`
- saved_item blocks on disk: `557`
- visible rows (incl. target): `20600`
- user_id n_distinct: `401.0`

### exact reference (test order): 600 of 600 rows, order matches (all expected rows)

- expected (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
- returned (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding FROM saved_item WHERE user_id = :user_id) SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector)
```

Plan:

```
Sort  (cost=666.73..668.23 rows=600 width=24) (actual time=0.236..0.250 rows=600 loops=1)
  Sort Key: ((own.embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 53kB
  Buffers: shared hit=29
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=37.06..625.54 rows=600 width=53) (actual time=0.022..0.085 rows=600 loops=1)
          Recheck Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
          Heap Blocks: exact=17
          Buffers: shared hit=26
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..36.91 rows=600 width=0) (actual time=0.019..0.020 rows=600 loops=1)
                Index Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
                Buffers: shared hit=9
  ->  CTE Scan on own  (cost=0.00..13.50 rows=600 width=24) (actual time=0.023..0.167 rows=600 loops=1)
        Buffers: shared hit=26
Planning:
  Buffers: shared hit=25
Planning Time: 0.039 ms
Execution Time: 0.274 ms
```

### test query: 600 of 600 rows, order matches (all expected rows)

- expected (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
- returned (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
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
Sort  (cost=654.73..656.23 rows=600 width=61) (actual time=0.153..0.167 rows=600 loops=1)
  Sort Key: ((embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector))
  Sort Method: quicksort  Memory: 76kB
  Buffers: shared hit=26
  ->  Bitmap Heap Scan on saved_item  (cost=37.06..627.04 rows=600 width=61) (actual time=0.015..0.086 rows=600 loops=1)
        Recheck Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
        Heap Blocks: exact=17
        Buffers: shared hit=26
        ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..36.91 rows=600 width=0) (actual time=0.011..0.012 rows=600 loops=1)
              Index Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
              Buffers: shared hit=9
Planning:
  Buffers: shared hit=3
Planning Time: 0.026 ms
Execution Time: 0.191 ms
```

### test query, HNSW forced: 0 of 600 rows, order differs (MISSING ROWS)

- expected (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
- returned (0): none
- missing (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=100.07..6005.50 rows=600 width=61) (actual time=0.062..0.062 rows=0 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
  Rows Removed by Filter: 40
  Buffers: shared hit=247
Planning:
  Buffers: shared hit=3
Planning Time: 0.017 ms
Execution Time: 0.067 ms
```

### test query, HNSW forced, iterative_scan=strict_order: 14 of 600 rows, order differs (MISSING ROWS)

- expected (600): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, … (all in the JSON output)
- returned (14): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `e9c085e6-0200-4c5b-8ac0-7e6c476b0e0a`, `d338bb2d-72d9-48d4-a605-4cd1c90dba96`, `105f304d-9502-4659-8496-ac588157354e`
- missing (586): `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `4046d493-062d-424c-b8c8-8284564fd116`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`, `41d076aa-ca25-49d6-9cf4-407fb5f65f99`, … (all in the JSON output)
- returned but not expected (0): none

Statement:

```sql
SELECT saved_item.id, saved_item.embedding 
FROM saved_item 
WHERE saved_item.user_id = $1::UUID ORDER BY saved_item.embedding <=> $2
```

Plan:

```
Index Scan using ix_saved_item_embedding on saved_item  (cost=100.07..6005.50 rows=600 width=61) (actual time=22.633..32.280 rows=14 loops=1)
  Order By: (embedding <=> '[0.9,0.1,0,0,0,0,0,0]'::vector)
  Filter: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
  Rows Removed by Filter: 19995
  Buffers: shared hit=60003
Planning:
  Buffers: shared hit=3
Planning Time: 0.051 ms
Execution Time: 32.291 ms
```

### exact reference (application order, top 20): 20 of 20 rows, order matches (all expected rows)

- expected (20): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4046d493-062d-424c-b8c8-8284564fd116`, `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `21e0280f-a88f-4ee4-8b05-f28e517079b0`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `c3a24ac7-7d2d-4544-a352-436ffae72db9`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `23dd379a-57ee-4f69-b9f5-8f2a39d84a1c`, `83a6cff2-e8ee-450b-a7c7-f7f910e3e07c`, `2051494a-3bac-4f11-a326-1dc2a1fa0f4a`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`
- returned (20): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4046d493-062d-424c-b8c8-8284564fd116`, `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `21e0280f-a88f-4ee4-8b05-f28e517079b0`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `c3a24ac7-7d2d-4544-a352-436ffae72db9`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `23dd379a-57ee-4f69-b9f5-8f2a39d84a1c`, `83a6cff2-e8ee-450b-a7c7-f7f910e3e07c`, `2051494a-3bac-4f11-a326-1dc2a1fa0f4a`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`
- missing (0): none
- returned but not expected (0): none

Statement:

```sql
WITH own AS MATERIALIZED (SELECT id, embedding, saved_at FROM saved_item WHERE user_id = :user_id AND status = 'done') SELECT id FROM own ORDER BY embedding <=> CAST(:question AS vector) NULLS LAST, saved_at DESC, id ASC LIMIT :limit
```

Plan:

```
Limit  (cost=656.51..656.56 rows=20 width=32) (actual time=0.221..0.223 rows=20 loops=1)
  Buffers: shared hit=32
  CTE own
    ->  Bitmap Heap Scan on saved_item  (cost=37.06..627.04 rows=600 width=61) (actual time=0.012..0.085 rows=600 loops=1)
          Recheck Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
          Filter: (status = 'done'::text)
          Heap Blocks: exact=17
          Buffers: shared hit=26
          ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..36.91 rows=600 width=0) (actual time=0.010..0.010 rows=600 loops=1)
                Index Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
                Buffers: shared hit=9
  ->  Sort  (cost=29.47..30.97 rows=600 width=32) (actual time=0.221..0.221 rows=20 loops=1)
        Sort Key: ((own.embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), own.saved_at DESC, own.id
        Sort Method: top-N heapsort  Memory: 27kB
        Buffers: shared hit=32
        ->  CTE Scan on own  (cost=0.00..13.50 rows=600 width=32) (actual time=0.012..0.172 rows=600 loops=1)
              Buffers: shared hit=26
Planning:
  Buffers: shared hit=27
Planning Time: 0.040 ms
Execution Time: 0.230 ms
```

### application L0: 20 of 20 rows, order matches (all expected rows)

- expected (20): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4046d493-062d-424c-b8c8-8284564fd116`, `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `21e0280f-a88f-4ee4-8b05-f28e517079b0`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `c3a24ac7-7d2d-4544-a352-436ffae72db9`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `23dd379a-57ee-4f69-b9f5-8f2a39d84a1c`, `83a6cff2-e8ee-450b-a7c7-f7f910e3e07c`, `2051494a-3bac-4f11-a326-1dc2a1fa0f4a`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`
- returned (20): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4046d493-062d-424c-b8c8-8284564fd116`, `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `21e0280f-a88f-4ee4-8b05-f28e517079b0`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `c3a24ac7-7d2d-4544-a352-436ffae72db9`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `23dd379a-57ee-4f69-b9f5-8f2a39d84a1c`, `83a6cff2-e8ee-450b-a7c7-f7f910e3e07c`, `2051494a-3bac-4f11-a326-1dc2a1fa0f4a`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`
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
Limit  (cost=644.51..644.56 rows=20 width=37) (actual time=0.145..0.147 rows=20 loops=1)
  Buffers: shared hit=26
  ->  Sort  (cost=644.51..646.01 rows=600 width=37) (actual time=0.145..0.145 rows=20 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: top-N heapsort  Memory: 27kB
        Buffers: shared hit=26
        ->  Bitmap Heap Scan on saved_item  (cost=37.06..628.54 rows=600 width=37) (actual time=0.015..0.100 rows=600 loops=1)
              Recheck Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
              Filter: (status = 'done'::text)
              Heap Blocks: exact=17
              Buffers: shared hit=26
              ->  Bitmap Index Scan on uq_saved_item_user_id_platform_platform_post_id  (cost=0.00..36.91 rows=600 width=0) (actual time=0.011..0.011 rows=600 loops=1)
                    Index Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
                    Buffers: shared hit=9
Planning:
  Buffers: shared hit=2
Planning Time: 0.028 ms
Execution Time: 0.152 ms
```

### application L0, HNSW forced: 20 of 20 rows, order matches (all expected rows)

- expected (20): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4046d493-062d-424c-b8c8-8284564fd116`, `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `21e0280f-a88f-4ee4-8b05-f28e517079b0`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `c3a24ac7-7d2d-4544-a352-436ffae72db9`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `23dd379a-57ee-4f69-b9f5-8f2a39d84a1c`, `83a6cff2-e8ee-450b-a7c7-f7f910e3e07c`, `2051494a-3bac-4f11-a326-1dc2a1fa0f4a`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`
- returned (20): `50a3692d-22aa-4996-8610-94ab058581ec`, `e48800a5-163e-4542-a0ea-e443117626cd`, `40cbdd8f-b941-41a7-be43-1a3ff05d003a`, `0ca4fcd6-fb58-4b93-8bdc-d8b1318871e1`, `c052f078-0f1a-4bae-8c0c-e0c66266c521`, `c724e5bd-3a75-498c-adbf-14afca8b7596`, `d1ad690a-f54f-4207-93ba-09713fa56a82`, `c8f5dcf6-6304-4b14-97f4-b0a83f830897`, `00939572-2fc2-4402-94eb-bde4bb200316`, `4046d493-062d-424c-b8c8-8284564fd116`, `83831220-1743-4107-b3cd-1d8c8d042085`, `caa37d3c-443c-4116-8f57-d49809dfdc87`, `21e0280f-a88f-4ee4-8b05-f28e517079b0`, `7a93c017-1005-4431-9b2b-a38fcd039328`, `c3a24ac7-7d2d-4544-a352-436ffae72db9`, `4ce4244f-4676-4774-84fc-a38f482b38d3`, `23dd379a-57ee-4f69-b9f5-8f2a39d84a1c`, `83a6cff2-e8ee-450b-a7c7-f7f910e3e07c`, `2051494a-3bac-4f11-a326-1dc2a1fa0f4a`, `6c552cfe-9e2c-4100-9f0f-af83e9ffc8fa`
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
Limit  (cost=10000001621.03..10000001621.08 rows=20 width=37) (actual time=43.333..43.334 rows=20 loops=1)
  Buffers: shared hit=135
  ->  Sort  (cost=10000001621.03..10000001622.53 rows=600 width=37) (actual time=0.156..0.157 rows=20 loops=1)
        Sort Key: ((embedding <=> '[1,0,0,0,0,0,0,0]'::vector)), saved_at DESC, id
        Sort Method: top-N heapsort  Memory: 27kB
        Buffers: shared hit=135
        ->  Index Scan using uq_saved_item_user_id_platform_platform_post_id on saved_item  (cost=0.41..1605.06 rows=600 width=37) (actual time=0.013..0.102 rows=600 loops=1)
              Index Cond: (user_id = 'ad01d416-52f3-4b09-81bf-ca999a70732a'::uuid)
              Filter: (status = 'done'::text)
              Buffers: shared hit=135
Planning:
  Buffers: shared hit=2
Planning Time: 0.072 ms
JIT:
  Functions: 7
  Options: Inlining true, Optimization true, Expressions true, Deforming true
  Timing: Generation 0.207 ms, Inlining 3.436 ms, Optimization 24.989 ms, Emission 14.752 ms, Total 43.384 ms
Execution Time: 43.560 ms
```
