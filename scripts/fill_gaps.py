"""Fill missing 800 block cache files of scripts/usdc_events.py with fewer, larger
queries to an endpoint that allows 10,000 block ranges, then split the logs back
into the 800 block files. Missing ranges need not be
contiguous: one query covers every gap inside a 10,000 block window.
Same logs, same files, fewer requests."""

import json
import sys
import time

sys.path.insert(0, "scripts")
import usdc_events as u  # noqa: E402

BIG = 10_000
EP = "https://rpc.mevblocker.io"


def main():
    b0, b1 = json.loads((u.CACHE / "bounds_2022-01-01_2023-07-01.json").read_text())
    ranges = []
    a = b0
    while a <= b1:
        b = min(a + u.STEP - 1, b1)
        if not (u.CACHE / f"{a}_{b}.json").exists():
            ranges.append((a, b))
        a = b + 1
    print(f"{len(ranges)} ranges missing", flush=True)
    i = 0
    while i < len(ranges):
        group = [ranges[i]]
        while i + len(group) < len(ranges):
            nxt = ranges[i + len(group)]
            if nxt[1] - group[0][0] < BIG:
                group.append(nxt)
            else:
                break
        lo, hi = group[0][0], group[-1][1]
        for attempt in range(8):
            try:
                reply = u._post({"jsonrpc": "2.0", "id": 1, "method": "eth_getLogs",
                                 "params": [{"address": u.TOKEN, "topics": [[u.BURN, u.MINT]],
                                             "fromBlock": hex(lo), "toBlock": hex(hi)}]}, EP)
                if "error" in reply:
                    raise RuntimeError(reply["error"])
                logs = reply["result"]
                break
            except Exception as e:
                print("retry", lo, e, flush=True)
                time.sleep(2 ** attempt)
        else:
            raise SystemExit(f"failed at {lo}")
        for a, b in group:
            part = [lg for lg in logs if a <= int(lg["blockNumber"], 16) <= b]
            (u.CACHE / f"{a}_{b}.json").write_text(json.dumps(part))
        i += len(group)
        print(f"  {i} of {len(ranges)}", flush=True)
        time.sleep(0.5)


if __name__ == "__main__":
    main()
