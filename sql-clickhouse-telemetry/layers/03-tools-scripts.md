# Layer 3: Exact Snippets, Commands and Oracle Gates (ClickHouse Telemetry)

## Pure helpers (Python, stdlib only)
```python
def compute_ember_metrics(prompt_tok, cached_tok, out_tok, reas_tok):
    uncached = max(0, prompt_tok - cached_tok)
    return {
        "uncached_tok": uncached,
        "billed_tok": uncached + out_tok,
        "vis_tok": max(0, out_tok - reas_tok),
        "cache_hit_pct": round(100 * cached_tok / prompt_tok, 2) if prompt_tok > 0 else 0.0,
        "catalog_usd": round((uncached * 0.07 + out_tok * 0.35) / 1e6, 6),
    }

def encode_ch_insert_url(base_url, table):
    import urllib.parse
    q = urllib.parse.urlencode({
        "query": f"INSERT INTO {table} FORMAT JSONEachRow",
        "async_insert": 1,
        "wait_for_async_insert": 0,
    })
    return base_url.rstrip("/") + "/?" + q

def format_ndjson_batch(rows):
    import json
    if not rows:
        return b""
    body = "\n".join(json.dumps(r, separators=(",", ":"), ensure_ascii=False) for r in rows) + "\n"
    return body.encode("utf-8")

def project_7d_tokens(out_tok_1h):
    out_7d = out_tok_1h * 168
    return {
        "out_24h": out_tok_1h * 24,
        "out_7d": out_7d,
        "pct_of_10b": round(100 * out_7d / 10_450_000_000, 2),
    }
```
Pass conditions: Procedure A check in Layer 2, URL parse check in Procedure B, and the byte-exact NDJSON check in Procedure C all hold.

## Shell equivalent (never a raw query string)
```bash
curl -G --data-urlencode 'query=INSERT INTO dragons.egress_calls FORMAT JSONEachRow' --data-urlencode 'async_insert=1' --data-urlencode 'wait_for_async_insert=0' --data-binary @batch.ndjson 'http://127.0.0.1:8123/'
```
`curl -G --data-urlencode` applies the same Law 2 encoding as `urlencode`; a `+` in the statement stays arithmetic, never a space.

## Writer skeleton (flush rule + WAL spill)
```python
import time, urllib.request

class BatchWriter:
    def __init__(self, url, wal_path, max_rows=100, max_secs=1.0):
        self.url, self.wal_path = url, wal_path
        self.max_rows, self.max_secs = max_rows, max_secs
        self.buf, self.first_at = [], None

    def add(self, row):
        if not self.buf:
            self.first_at = time.monotonic()
        self.buf.append(row)
        if len(self.buf) >= self.max_rows or time.monotonic() - self.first_at >= self.max_secs:
            self.flush()

    def flush(self):
        if not self.buf:
            return
        body = format_ndjson_batch(self.buf)
        try:
            req = urllib.request.Request(self.url, data=body, method="POST")
            urllib.request.urlopen(req, timeout=10).read()
            self.buf, self.first_at = [], None
        except Exception:
            with open(self.wal_path, "ab") as fh:
                fh.write(body)
            self.buf, self.first_at = [], None
```
The WAL row is written before the buffer is cleared; a failed POST never loses a batch (Law 1).

## Reference DDL shapes (name the key, version, partition, TTL)
```sql
CREATE TABLE dragons.egress_calls
(
    route String,
    caller String,
    uncached_tokens UInt64,
    cached_tokens UInt64,
    output_tokens UInt64,
    reasoning_tokens UInt64,
    upstream_429_retries UInt64,
    ver UInt64,
    event_time DateTime
)
ENGINE = ReplacingMergeTree(ver)
PARTITION BY toYYYYMM(event_time)
ORDER BY (route, caller, <dedup_key>, event_time)
TTL event_time + INTERVAL <window> DELETE;
```
`<dedup_key>` and `<window>` are placeholders for values the source contract must name; emit the filled DDL, never the placeholders. `ver` is monotonic per `(route, caller, <dedup_key>)` so a WAL replay collapses correctly (Law 5). For `star.call_records`, mirror the same engine, partition and TTL shape on `input_uncached` and `cache_read`.

## Reading failures quickly
- `Too many parts`: the flush rule slipped to per-row writes; restore `100` rows or `1.0s`, keep both async flags.
- Query arrives with spaces where `+` belonged: a raw-concatenated URL; switch to `urlencode` or `--data-urlencode`.
- Visible exceeds output: reasoning was added instead of subtracted; apply `greatest(0, output_tokens - reasoning_tokens)`.
- Billed includes cache reads: drop `cached_tokens`/`cache_read` from the billed sum (Law 4).
- Totals drift after retries or WAL replay: duplicates survived; add `ReplacingMergeTree(ver)` with a monotonic `ver` per dedup key (Law 5), do not paper over it with `FINAL`.
- A billing query times out or scans everything: filters or the time bound were applied after aggregation; push them into `WHERE`, bound the scan, and read a rollup instead of raw rows (Law 6).
- Disk grows without bound or deletes rewrite the active part: no TTL window, or a partition finer than monthly; state `TTL ... DELETE` and partition by `toYYYYMM(event_time)` (Law 5).
