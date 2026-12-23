"""Rebuild data/processed/usdc_burns.csv.gz and usdc_daily_flows.csv from chain logs.

Reads Mint and Burn logs of the USDC token on Ethereum from a public JSON RPC
endpoint, in ranges of 10,000 blocks, caching each range as raw JSON under
data/cache/usdc_logs so an interrupted run resumes. Raw logs are not committed.

Contract and events, as confirmed on 24 Dec 2026:
  address 0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48, listed by Circle at
  https://developers.circle.com/stablecoins/usdc-contract-addresses
  event Burn(address indexed burner, uint256 amount)
  event Mint(address indexed minter, address indexed to, uint256 amount)
  from contracts/v1/FiatTokenV1.sol in https://github.com/circlefin/stablecoin-evm

Usage: python scripts/usdc_events.py [--fetch] [--start 2022-01-01] [--end 2023-07-01]
Without --fetch only the cache is used.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import gzip
import json
import socket
import time
import urllib.request
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "cache" / "usdc_logs"
OUT = ROOT / "data" / "processed"
TOKEN = "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48"
# Free public endpoints that need no account or key. Cloudflare's gateway caps a
# log query at 800 blocks and a batch at 10 calls, so those are the units used.
ENDPOINTS = ["https://cloudflare-eth.com", "https://rpc.flashbots.net", "https://rpc.mevblocker.io"]
STEP = 800
BATCH = 10
DECIMALS = 6


# Keccak-256 (the pre standard padding used by Ethereum), written out so the
# event topics are derived from their signatures rather than pasted in.
_RC = [
    0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
    0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
    0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
    0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
    0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
    0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
]
_ROT = [[0, 36, 3, 41, 18], [1, 44, 10, 45, 2], [62, 6, 43, 15, 61],
        [28, 55, 25, 21, 56], [27, 20, 39, 8, 14]]
_M = (1 << 64) - 1


def _rol(x: int, n: int) -> int:
    return ((x << n) | (x >> (64 - n))) & _M if n else x


def _f(a):
    for rc in _RC:
        c = [a[x][0] ^ a[x][1] ^ a[x][2] ^ a[x][3] ^ a[x][4] for x in range(5)]
        d = [c[(x - 1) % 5] ^ _rol(c[(x + 1) % 5], 1) for x in range(5)]
        a = [[a[x][y] ^ d[x] for y in range(5)] for x in range(5)]
        b = [[0] * 5 for _ in range(5)]
        for x in range(5):
            for y in range(5):
                b[y][(2 * x + 3 * y) % 5] = _rol(a[x][y], _ROT[x][y])
        a = [[b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y]) for y in range(5)]
             for x in range(5)]
        a[0][0] ^= rc
    return a


def keccak256(data: bytes) -> bytes:
    rate = 136
    msg = bytearray(data) + b"\x01"
    while len(msg) % rate:
        msg.append(0)
    msg[-1] |= 0x80
    a = [[0] * 5 for _ in range(5)]
    for off in range(0, len(msg), rate):
        block = msg[off:off + rate]
        for i in range(rate // 8):
            x, y = i % 5, i // 5
            a[x][y] ^= int.from_bytes(block[8 * i:8 * i + 8], "little")
        a = _f(a)
    out = b"".join(a[i % 5][i // 5].to_bytes(8, "little") for i in range(4))
    return out


def topic(signature: str) -> str:
    return "0x" + keccak256(signature.encode()).hex()


BURN = topic("Burn(address,uint256)")
MINT = topic("Mint(address,address,uint256)")


_getaddrinfo = socket.getaddrinfo


def _ipv4_only(host, port, family=0, *args, **kwargs):
    # Some networks advertise IPv6 routes that then stall; curl falls back fast,
    # urllib does not. IPv4 alone is reliable for these endpoints.
    return _getaddrinfo(host, port, socket.AF_INET, *args, **kwargs)


socket.getaddrinfo = _ipv4_only


def _post(payload, endpoint: str):
    body = json.dumps(payload).encode()
    req = urllib.request.Request(endpoint, body, {"content-type": "application/json",
                                                  "user-agent": "pegstress-data/0.2"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def call(method: str, params: list):
    last = None
    for attempt in range(7):
        for ep in ENDPOINTS:
            try:
                reply = _post({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, ep)
                if "error" in reply:
                    raise RuntimeError(f"{ep}: {reply['error']}")
                return reply["result"]
            except Exception as e:  # network or server error: try the next one
                last = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"all endpoints failed: {last}")


def call_batch(method: str, param_list: list) -> list:
    """Results in the order of param_list; every call must succeed."""
    payload = [{"jsonrpc": "2.0", "id": i, "method": method, "params": p}
               for i, p in enumerate(param_list)]
    last = None
    for attempt in range(7):
        for ep in ENDPOINTS:
            try:
                reply = _post(payload, ep)
                if not isinstance(reply, list):
                    raise RuntimeError(f"{ep}: {reply}")
                by_id = {r["id"]: r for r in reply}
                if len(by_id) != len(payload) or any("result" not in r or r["result"] is None
                                                     for r in reply):
                    raise RuntimeError(f"{ep}: incomplete batch")
                return [by_id[i]["result"] for i in range(len(payload))]
            except Exception as e:
                last = e
        time.sleep(2 ** attempt)
    raise RuntimeError(f"all endpoints failed: {last}")


TS_FILE = CACHE / "block_times.json"  # replaced per shard in main
_ts_cache: dict[int, int] = {}


def load_times() -> None:
    for f in sorted(CACHE.glob("block_times*.json")):
        _ts_cache.update({int(k): v for k, v in json.loads(f.read_text()).items()})


def save_times() -> None:
    tmp = TS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({str(k): v for k, v in _ts_cache.items()}))
    tmp.replace(TS_FILE)


def fill_times(blocks: list[int]) -> None:
    todo = sorted(set(b for b in blocks if b not in _ts_cache))
    for i in range(0, len(todo), BATCH):
        chunk = todo[i:i + BATCH]
        res = call_batch("eth_getBlockByNumber", [[hex(n), False] for n in chunk])
        for n, blk in zip(chunk, res):
            if int(blk["number"], 16) != n:
                raise RuntimeError(f"asked for block {n}, got {blk['number']}")
            _ts_cache[n] = int(blk["timestamp"], 16)
        if (i // BATCH) % 100 == 0:
            save_times()
            print(f"  block times {i + len(chunk)} of {len(todo)}", flush=True)
        time.sleep(0.05)
    save_times()


def block_time(n: int) -> int:
    if n not in _ts_cache:
        fill_times([n])
    return _ts_cache[n]


def first_block_at(ts: int) -> int:
    # Search from the London fork (block 12,965,000, 5 Aug 2021); every date
    # used here is later.
    lo, hi = 12_965_000, int(call("eth_blockNumber", []), 16)
    while lo < hi:
        mid = (lo + hi) // 2
        if block_time(mid) < ts:
            lo = mid + 1
        else:
            hi = mid
    return lo


def fetch_range(a: int, b: int) -> list:
    path = CACHE / f"{a}_{b}.json"
    if path.exists():
        return json.loads(path.read_text())
    logs = call("eth_getLogs", [{"address": TOKEN, "topics": [[BURN, MINT]],
                                 "fromBlock": hex(a), "toBlock": hex(b)}])
    path.write_text(json.dumps(logs))
    time.sleep(0.05)
    return logs


def utc(s: str) -> int:
    return int(dt.datetime.fromisoformat(s).replace(tzinfo=dt.timezone.utc).timestamp())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    ap.add_argument("--start", default="2022-01-01")
    ap.add_argument("--end", default="2023-07-01", help="exclusive")
    ap.add_argument("--shard", default="0/1", help="i/n: fetch every n-th range from i")
    args = ap.parse_args()
    shard, shards = (int(x) for x in args.shard.split("/"))
    global TS_FILE
    if shards > 1:
        TS_FILE = CACHE / f"block_times_{shard}.json"
    CACHE.mkdir(parents=True, exist_ok=True)
    load_times()
    bounds = CACHE / f"bounds_{args.start}_{args.end}.json"
    if bounds.exists():
        b0, b1 = json.loads(bounds.read_text())
    else:
        if not args.fetch:
            raise SystemExit("no cached block bounds; run with --fetch")
        b0, b1 = first_block_at(utc(args.start)), first_block_at(utc(args.end)) - 1
        bounds.write_text(json.dumps([b0, b1]))
    print(f"blocks {b0} to {b1}")
    logs = []
    a = b0
    k = -1
    while a <= b1:
        b = min(a + STEP - 1, b1)
        k += 1
        if k % shards != shard:
            a = b + 1
            continue
        if not args.fetch and not (CACHE / f"{a}_{b}.json").exists():
            raise SystemExit(f"range {a}_{b} not cached; run with --fetch")
        logs.extend(fetch_range(a, b))
        if (a - b0) % (500 * STEP) == 0:
            print(f"  at block {a}, {len(logs)} logs", flush=True)
        a = b + 1
    blocks = [int(lg["blockNumber"], 16) for lg in logs]
    if args.fetch:
        fill_times(blocks)
    missing = [n for n in blocks if n not in _ts_cache]
    if missing:
        raise SystemExit(f"{len(missing)} block times not cached; run with --fetch")
    for lg in logs:  # the time always comes from the block itself
        lg["blockTimestamp"] = hex(_ts_cache[int(lg["blockNumber"], 16)])
    write(logs, args.start, args.end)


def write(logs: list, start: str, end: str) -> None:
    seen = set()
    burns, mints = [], []
    for lg in logs:
        key = (lg["transactionHash"], int(lg["logIndex"], 16))
        if key in seen or lg.get("removed"):
            continue
        seen.add(key)
        if lg["address"].lower() != TOKEN:
            continue
        t = int(lg["blockTimestamp"], 16)
        amt = int(lg["data"], 16)
        row = (t, int(lg["blockNumber"], 16), int(lg["logIndex"], 16), lg["transactionHash"])
        if lg["topics"][0] == BURN:
            burns.append(row + ("0x" + lg["topics"][1][-40:], amt))
        elif lg["topics"][0] == MINT:
            mints.append(row + ("0x" + lg["topics"][1][-40:], "0x" + lg["topics"][2][-40:], amt))
    burns.sort(key=lambda r: (r[1], r[2]))
    mints.sort(key=lambda r: (r[1], r[2]))
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.open(OUT / "usdc_burns.csv.gz", "wt", newline="") as fh:
        fh.write(f"# USDC Burn events on Ethereum, token {TOKEN}, {start} to {end} exclusive, UTC.\n"
                 "# Rebuilt by scripts/usdc_events.py from public RPC logs. amount_micro is in\n"
                 "# millionths of a dollar (6 decimals). One row per log.\n")
        w = csv.writer(fh)
        w.writerow(["unix_time", "block", "log_index", "tx_hash", "burner", "amount_micro"])
        w.writerows(burns)
    with gzip.open(OUT / "usdc_mints.csv.gz", "wt", newline="") as fh:
        fh.write(f"# USDC Mint events on Ethereum, token {TOKEN}, {start} to {end} exclusive, UTC.\n"
                 "# Rebuilt by scripts/usdc_events.py. amount_micro in millionths of a dollar.\n")
        w = csv.writer(fh)
        w.writerow(["unix_time", "block", "log_index", "tx_hash", "minter", "to", "amount_micro"])
        w.writerows(mints)
    day = defaultdict(lambda: [0, 0, 0, 0])
    for r in burns:
        d = dt.datetime.fromtimestamp(r[0], dt.timezone.utc).date().isoformat()
        day[d][0] += r[5]
        day[d][1] += 1
    for r in mints:
        d = dt.datetime.fromtimestamp(r[0], dt.timezone.utc).date().isoformat()
        day[d][2] += r[6]
        day[d][3] += 1
    with open(OUT / "usdc_daily_flows.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "burn_micro", "burn_count", "mint_micro", "mint_count"])
        for d in sorted(day):
            w.writerow([d] + day[d])
    print(f"{len(burns)} burns, {len(mints)} mints, {len(day)} days")


if __name__ == "__main__":
    main()
