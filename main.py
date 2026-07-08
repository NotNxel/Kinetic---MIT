#!/usr/bin/env python3
"""
OpenSky Network ADS-B Multi-Day Regional Logger (30-60+ days)
================================================================

Polls the OpenSky Network REST API's `/states/all` endpoint for a chosen
region (bounding box) and logs state vectors to CSV, continuously, over a
long window (e.g. 30-60 days).

WHY THIS IS DIFFERENT FROM A SIMPLE "run for N days" LOOP
-----------------------------------------------------------
A single Python process is NOT reliable for 30-60 days straight — laptops
sleep, processes get OOM-killed, networks blip, terminals close. So this
script is built to be:

  1. RESUMABLE — it writes a small JSON checkpoint file. If the process
     dies and you restart it, it picks up where it left off instead of
     restarting the whole 30/60-day window.
  2. ONE CSV PER DAY — easier to inspect, re-download, or re-process than
     one multi-GB file, and a corrupt/incomplete file only affects one day.
  3. LOW-FREQUENCY BY DEFAULT — polling every 5 minutes instead of every
     minute, because your OpenSky credit budget has to last 30-60 days,
     not 24 hours.

HOW TO ACTUALLY KEEP IT RUNNING FOR 30-60 DAYS
------------------------------------------------
Run it on a machine that stays on (a cheap always-on Linux box, a
Raspberry Pi, or a small cloud VM), using one of:

  a) systemd (recommended on Linux):
       Create /etc/systemd/system/opensky-logger.service:

         [Unit]
         Description=OpenSky ADS-B logger
         After=network-online.target

         [Service]
         WorkingDirectory=/home/youruser/opensky
         ExecStart=/usr/bin/python3 /home/youruser/opensky/opensky_multiday_logger.py --auto
         Restart=always
         RestartSec=30
         Environment=OPENSKY_CLIENT_ID=xxx
         Environment=OPENSKY_CLIENT_SECRET=yyy

         [Install]
         WantedBy=multi-user.target

       Then: sudo systemctl enable --now opensky-logger

  b) A restart-loop wrapper (simplest, no systemd needed):

         #!/bin/bash
         while true; do
             python3 opensky_multiday_logger.py --auto
             echo "Logger exited, restarting in 30s..."
             sleep 30
         done

     Run that with: nohup ./run_logger.sh &

  Either way, because of the checkpoint file, restarts are safe — the
  script just resumes.

FOR REAL BULK HISTORICAL DATA (an alternative worth knowing about)
---------------------------------------------------------------------
If you don't strictly need to poll live for weeks, OpenSky also offers
an academic/research Trino database with full historical ADS-B history
you can query directly (no live polling required) — but it requires
applying for a research account. See:
https://opensky-network.org/data/apply
That's the "proper" way to get bulk historical months of data; this
script is the practical way to do it with just the public REST API.

Usage
-----
    python3 opensky_multiday_logger.py            # interactive setup
    python3 opensky_multiday_logger.py --auto      # resume/run using saved checkpoint,
                                                     # no prompts (for systemd/cron use)
"""

import csv
import json
import os
import sys
import time
import signal
from datetime import datetime, timedelta, timezone

import requests

# --------------------------------------------------------------------------
# Config
# --------------------------------------------------------------------------

TOKEN_URL = (
    "https://auth.opensky-network.org/auth/realms/"
    "opensky-network/protocol/openid-connect/token"
)
STATES_URL = "https://opensky-network.org/api/states/all"

DEFAULT_POLL_INTERVAL_SECONDS = 300   # 5 minutes — safer for long, multi-day runs
TOKEN_REFRESH_MARGIN = 30             # refresh token this many seconds early
STATE_FILE = "opensky_logger_state.json"
OUTPUT_DIR = "opensky_data"

REGIONS = {
    "Boston":        (41.9, -71.6, 42.7, -70.5),
    "New York":      (40.3, -74.6, 41.2, -73.3),
    "Los Angeles":   (33.5, -118.9, 34.5, -117.5),
    "Chicago":       (41.5, -88.3, 42.3, -87.3),
    "San Francisco": (37.2, -122.7, 38.1, -121.7),
    "Seattle":       (47.2, -122.8, 48.0, -121.8),
    "Miami":         (25.4, -80.6, 26.3, -80.0),
    "Dallas":        (32.4, -97.4, 33.2, -96.3),
    "Atlanta":       (33.3, -84.9, 34.1, -83.9),
    "Denver":        (39.4, -105.4, 40.2, -104.3),
    "London":        (51.1, -0.9, 51.9, 0.6),
    "Custom (enter your own bounding box)": None,
}

CSV_COLUMNS = [
    "query_timestamp_utc",
    "icao24",
    "callsign",
    "origin_country",
    "time_position",
    "last_contact",
    "longitude",
    "latitude",
    "baro_altitude",
    "on_ground",
    "velocity",
    "true_track",
    "vertical_rate",
    "sensors",
    "geo_altitude",
    "squawk",
    "spi",
    "position_source",
]

_stop = False


def _handle_sigterm(signum, frame):
    global _stop
    print("\nStop signal received — finishing current poll then exiting cleanly...")
    _stop = True


signal.signal(signal.SIGINT, _handle_sigterm)
signal.signal(signal.SIGTERM, _handle_sigterm)


# --------------------------------------------------------------------------
# Setup / interactive prompts (skipped when resuming with --auto)
# --------------------------------------------------------------------------

def choose_region():
    print("\nWhich region do you want ADS-B data for?\n")
    names = list(REGIONS.keys())
    for i, name in enumerate(names, start=1):
        print(f"  {i}. {name}")

    while True:
        choice = input(f"\nEnter a number (1-{len(names)}): ").strip()
        if choice.isdigit() and 1 <= int(choice) <= len(names):
            name = names[int(choice) - 1]
            break
        print("Invalid choice, try again.")

    bbox = REGIONS[name]
    if bbox is None:
        print("\nEnter a custom bounding box (WGS84 decimal degrees).")
        lamin = float(input("  min latitude  (lamin): ").strip())
        lomin = float(input("  min longitude (lomin): ").strip())
        lamax = float(input("  max latitude  (lamax): ").strip())
        lomax = float(input("  max longitude (lomax): ").strip())
        bbox = (lamin, lomin, lamax, lomax)
        name = "Custom"

    return name, bbox


def choose_days():
    while True:
        raw = input("\nHow many days should this run for? (e.g. 30, 45, 60): ").strip()
        if raw.isdigit() and int(raw) > 0:
            return int(raw)
        print("Enter a positive whole number.")


def choose_poll_interval():
    raw = input(
        f"\nPoll interval in seconds [default {DEFAULT_POLL_INTERVAL_SECONDS} = 5 min]: "
    ).strip()
    if raw.isdigit() and int(raw) > 0:
        return int(raw)
    return DEFAULT_POLL_INTERVAL_SECONDS


def get_credentials():
    client_id = os.environ.get("OPENSKY_CLIENT_ID")
    client_secret = os.environ.get("OPENSKY_CLIENT_SECRET")

    if not client_id and sys.stdin.isatty():
        client_id = input("\nOpenSky client_id: ").strip()
    if not client_secret and sys.stdin.isatty():
        client_secret = input("OpenSky client_secret: ").strip()

    if not client_id or not client_secret:
        print(
            "\nNo credentials found — continuing WITHOUT authentication.\n"
            "You'll be limited to OpenSky's anonymous rate limits, which "
            "is NOT recommended for a 30-60 day run. Set OPENSKY_CLIENT_ID "
            "and OPENSKY_CLIENT_SECRET env vars for best results."
        )
        return None, None

    return client_id, client_secret


# --------------------------------------------------------------------------
# Checkpoint state
# --------------------------------------------------------------------------

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return None


def save_state(state):
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=2)
    os.replace(tmp, STATE_FILE)


def build_new_state(region_name, bbox, days, poll_interval):
    now = datetime.now(timezone.utc)
    return {
        "region_name": region_name,
        "bbox": list(bbox),
        "start_ts": now.isoformat(),
        "end_ts": (now + timedelta(days=days)).isoformat(),
        "poll_interval_seconds": poll_interval,
        "total_rows_written": 0,
        "total_polls": 0,
        "last_poll_ts": None,
    }


# --------------------------------------------------------------------------
# OAuth token
# --------------------------------------------------------------------------

class TokenManager:
    def __init__(self, client_id, client_secret):
        self.client_id = client_id
        self.client_secret = client_secret
        self.token = None
        self.expires_at = None

    def get_token(self):
        if not self.client_id:
            return None
        if self.token and self.expires_at and datetime.now() < self.expires_at:
            return self.token
        return self._refresh()

    def _refresh(self):
        resp = requests.post(
            TOKEN_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        self.token = data["access_token"]
        expires_in = data.get("expires_in", 1800)
        self.expires_at = datetime.now() + timedelta(
            seconds=expires_in - TOKEN_REFRESH_MARGIN
        )
        return self.token


# --------------------------------------------------------------------------
# Fetch / write
# --------------------------------------------------------------------------

def fetch_states(bbox, token):
    lamin, lomin, lamax, lomax = bbox
    params = {"lamin": lamin, "lomin": lomin, "lamax": lamax, "lomax": lomax}
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    resp = requests.get(STATES_URL, params=params, headers=headers, timeout=20)
    if resp.status_code == 429:
        raise requests.exceptions.HTTPError("429 Too Many Requests (rate limited)")
    resp.raise_for_status()
    return resp.json()


def day_csv_path(region_name, day_date):
    safe_name = region_name.lower().replace(" ", "_")
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return os.path.join(OUTPUT_DIR, f"opensky_{safe_name}_{day_date}.csv")


def get_writer_for_today(region_name, current_writer_info):
    """Returns info dict for today's file, opening a new one (with header)
    if the day has rolled over since the last poll."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if current_writer_info and current_writer_info["day"] == today:
        return current_writer_info

    if current_writer_info:
        current_writer_info["file"].close()

    path = day_csv_path(region_name, today)
    file_exists = os.path.exists(path)
    f = open(path, "a", newline="")
    writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
    if not file_exists:
        writer.writeheader()
        f.flush()
    return {"day": today, "file": f, "writer": writer, "path": path}


def write_rows(writer, payload):
    states = payload.get("states") or []
    query_time = datetime.now(timezone.utc).isoformat()
    for s in states:
        row = {
            "query_timestamp_utc": query_time,
            "icao24": s[0],
            "callsign": (s[1] or "").strip() if s[1] else "",
            "origin_country": s[2],
            "time_position": s[3],
            "last_contact": s[4],
            "longitude": s[5],
            "latitude": s[6],
            "baro_altitude": s[7],
            "on_ground": s[8],
            "velocity": s[9],
            "true_track": s[10],
            "vertical_rate": s[11],
            "sensors": s[12],
            "geo_altitude": s[13],
            "squawk": s[14],
            "spi": s[15],
            "position_source": s[16],
        }
        writer.writerow(row)
    return len(states)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------

def main():
    auto_mode = "--auto" in sys.argv

    state = load_state()

    if state is None:
        if auto_mode:
            print(
                f"No checkpoint file ({STATE_FILE}) found and --auto was passed. "
                "Run once interactively first to configure region/days, "
                "or drop --auto to set up now."
            )
            if not sys.stdin.isatty():
                sys.exit(1)
        region_name, bbox = choose_region()
        days = choose_days()
        poll_interval = choose_poll_interval()
        state = build_new_state(region_name, bbox, days, poll_interval)
        save_state(state)
    else:
        print(f"Resuming existing run from checkpoint ({STATE_FILE}):")
        print(f"  Region: {state['region_name']}  bbox={tuple(state['bbox'])}")
        print(f"  Window: {state['start_ts']}  ->  {state['end_ts']}")
        print(f"  Progress so far: {state['total_polls']} polls, "
              f"{state['total_rows_written']} rows written")

    client_id, client_secret = get_credentials()
    token_mgr = TokenManager(client_id, client_secret)

    region_name = state["region_name"]
    bbox = tuple(state["bbox"])
    end_time = datetime.fromisoformat(state["end_ts"])
    start_time = datetime.fromisoformat(state["start_ts"])
    poll_interval = state["poll_interval_seconds"]

    print(f"\nLogging ADS-B data for '{region_name}' bbox={bbox}")
    print(f"Polling every {poll_interval}s until {end_time.isoformat()}")
    print(f"Writing daily CSVs to: {OUTPUT_DIR}/")
    print("Safe to stop (Ctrl+C) and restart any time — progress is checkpointed.\n")

    writer_info = None

    while not _stop:
        now = datetime.now(timezone.utc)
        if now >= end_time:
            print(f"\nReached end of {(end_time - start_time).days}-day window. Done.")
            break

        poll_start = time.monotonic()
        try:
            writer_info = get_writer_for_today(region_name, writer_info)
            token = token_mgr.get_token()
            payload = fetch_states(bbox, token)
            n = write_rows(writer_info["writer"], payload)
            writer_info["file"].flush()

            state["total_rows_written"] += n
            state["total_polls"] += 1
            state["last_poll_ts"] = now.isoformat()
            save_state(state)

            remaining = end_time - now
            print(
                f"[{now.strftime('%Y-%m-%d %H:%M:%S UTC')}] "
                f"poll #{state['total_polls']}: {n} aircraft -> {writer_info['path']} "
                f"(remaining: {remaining.days}d {remaining.seconds // 3600}h)"
            )
        except requests.exceptions.HTTPError as e:
            print(f"  Request error: {e} — backing off 60s")
            time.sleep(60)
            continue
        except requests.exceptions.RequestException as e:
            print(f"  Network error: {e} — retrying in 30s")
            time.sleep(30)
            continue

        elapsed_poll = time.monotonic() - poll_start
        sleep_for = max(0, poll_interval - elapsed_poll)
        # Sleep in short chunks so Ctrl+C / SIGTERM is responsive
        slept = 0
        while slept < sleep_for and not _stop:
            chunk = min(5, sleep_for - slept)
            time.sleep(chunk)
            slept += chunk

    if writer_info:
        writer_info["file"].close()

    print(
        f"\nTotal so far: {state['total_polls']} polls, "
        f"{state['total_rows_written']} rows across all days. "
        f"Re-run this script (or the --auto wrapper) any time to resume."
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
