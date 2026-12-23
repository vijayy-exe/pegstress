"""Fill the block time cache for every block that has a cached log.

Times reported by the node inside a log (blockTimestamp) are used where present;
the rest are read from eth_getBlockByNumber in batches, split between two free
endpoints with their own batch limits. Writes block_times_fill_<i>.json, which
scripts/usdc_events.py loads with the other time files.

Usage: python scripts/fill_times.py <part> <parts> <endpoint> <batch>
"""

import json
import sys
import time

sys.path.insert(0, "scripts")
import usdc_events as u  # noqa: E402


def main():
    part, parts, ep, batch = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], int(sys.argv[4])
    u.load_times()
    out = u.CACHE / f"block_times_fill_{part}.json"
    have = dict(u._ts_cache)
    if out.exists():
        have.update({int(k): v for k, v in json.loads(out.read_text()).items()})
    mine = {}
    todo = set()
    for f in u.CACHE.glob("*_*.json"):
        if not f.name[0].isdigit():
            continue
        for lg in json.loads(f.read_text()):
            n = int(lg["blockNumber"], 16)
            ts = int(lg.get("blockTimestamp", "0x0"), 16)
            if ts:
                mine[n] = ts
            elif n not in have:
                todo.add(n)
    todo = sorted(n for n in todo if n not in mine and n % parts == part)
    print(f"{len(mine)} times from logs, {len(todo)} to fetch", flush=True)
    for i in range(0, len(todo), batch):
        chunk = todo[i:i + batch]
        payload = [{"jsonrpc": "2.0", "id": j, "method": "eth_getBlockByNumber",
                    "params": [hex(n), False]} for j, n in enumerate(chunk)]
        for attempt in range(10):
            try:
                reply = u._post(payload, ep)
                by = {r["id"]: r.get("result") for r in reply}
                assert all(by.get(j) for j in range(len(chunk)))
                break
            except Exception as e:
                print("retry", e if not isinstance(e, AssertionError) else "incomplete", flush=True)
                time.sleep(min(60, 2 ** attempt))
        else:
            raise SystemExit("failed")
        for j, n in enumerate(chunk):
            assert int(by[j]["number"], 16) == n
            mine[n] = int(by[j]["timestamp"], 16)
        if (i // batch) % 50 == 0:
            out.write_text(json.dumps({str(k): v for k, v in mine.items()}))
            print(f"  {i + len(chunk)} of {len(todo)}", flush=True)
        time.sleep(0.2)
    out.write_text(json.dumps({str(k): v for k, v in mine.items()}))
    print("done", flush=True)


if __name__ == "__main__":
    main()
