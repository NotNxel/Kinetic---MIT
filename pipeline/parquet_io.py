"""Atomic Parquet writes and Hive-style path helpers for the raw/clean layers.

Raw layer: one immutable file per poll, written atomically (tmp + os.replace,
same pattern as the existing checkpoint's save_state()) so a crash mid-write
can never corrupt a previously-completed poll.

Clean layer: one file per region-day, produced only by compaction
(pipeline/compact.py) — never written incrementally.
"""

import os

import pyarrow as pa
import pyarrow.parquet as pq

from pipeline.config import CLEAN_DIR, RAW_DIR


def atomic_write_parquet(df, path, schema):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    table = pa.Table.from_pandas(df, schema=schema, preserve_index=False)
    pq.write_table(table, tmp, compression="snappy")
    os.replace(tmp, path)


def raw_partition_dir(region_slug, date_str):
    return os.path.join(RAW_DIR, f"region={region_slug}", f"date={date_str}")


def raw_poll_path(region_slug, date_str, poll_ts_str):
    safe_ts = poll_ts_str.replace(":", "-")
    return os.path.join(raw_partition_dir(region_slug, date_str), f"{safe_ts}.parquet")


def raw_migrated_path(region_slug, date_str):
    return os.path.join(raw_partition_dir(region_slug, date_str), "migrated_from_csv.parquet")


def clean_partition_dir(region_slug, date_str):
    return os.path.join(CLEAN_DIR, f"region={region_slug}", f"date={date_str}")


def clean_partition_path(region_slug, date_str):
    return os.path.join(clean_partition_dir(region_slug, date_str), "data.parquet")
