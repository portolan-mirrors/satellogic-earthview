"""Fetch every publisher STAC item JSON listed by the day catalogs.

    python3 tools/fetch_items.py <item_hrefs.txt> <shard_dir> [limit]

Writes <shard_dir>/shard-NNNNN.ndjson.gz, 50,000 items each, in the sorted
order of item_hrefs.txt (from tools/list_items.py). Resumable: a shard on
disk is kept only if its items' self links are exactly that shard's hrefs.
Any other shard is fetched again, so a run with a limit, or a run over a
changed list, cannot leave a stale shard behind. CONC sets the number of
concurrent connections (default 32).
"""
import asyncio, gzip, json, os, sys, time, zlib
import aiohttp
CONC = int(os.environ.get("CONC", "32"))
SHARD = 50000
hrefs = open(sys.argv[1]).read().split()
out = sys.argv[2]; os.makedirs(out, exist_ok=True)
limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
if limit: hrefs = hrefs[:limit]

async def get(sess, h):
    for attempt in range(8):
        try:
            async with sess.get(h) as r:
                if r.status == 200:
                    return await r.text()
                if r.status in (403, 404):
                    raise RuntimeError(f"{r.status} {h}")
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(0.5 * 2 ** attempt)
    raise RuntimeError(f"gave up {h}")

async def shard(sess, i, chunk):
    path = f"{out}/shard-{i:05d}.ndjson.gz"
    if os.path.exists(path):
        try:
            with gzip.open(path, "rt") as f:
                have = [next(l["href"] for l in json.loads(line)["links"] if l["rel"] == "self")
                        for line in f]
        except (OSError, EOFError, ValueError, KeyError, TypeError, StopIteration, zlib.error):
            have = None  # truncated, malformed, or an item without a self link
        if have == chunk:
            return 0
        print(f"shard {i}: on disk it does not match the href list; fetching again", flush=True)
    sem = asyncio.Semaphore(CONC)
    async def one(h):
        async with sem: return await get(sess, h)
    texts = await asyncio.gather(*(one(h) for h in chunk))
    docs = [json.loads(t) for t in texts]
    for h, d in zip(chunk, docs):
        selfs = [l.get("href") for l in d.get("links") or [] if isinstance(l, dict) and l.get("rel") == "self"]
        if selfs != [h]:
            raise SystemExit(f"{h}: the item's self link is {selfs}; the cached shard is left as it was")
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt") as f:
        for d in docs:
            f.write(json.dumps(d, separators=(",", ":")) + "\n")
    os.rename(tmp, path)
    return len(chunk)

async def main():
    conn = aiohttp.TCPConnector(limit=CONC, ttl_dns_cache=300)
    async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=60)) as sess:
        t0 = time.time(); done = 0
        stale = sorted(set(os.listdir(out)) - {f"shard-{i // SHARD:05d}.ndjson.gz"
                                                for i in range(0, len(hrefs), SHARD)})
        stale = [f for f in stale if f.startswith("shard-") and f.endswith(".ndjson.gz")]
        if stale:
            raise SystemExit(f"{out} holds shards beyond this href list: {stale[:3]}; remove them")
        for i in range(0, len(hrefs), SHARD):
            done += await shard(sess, i // SHARD, hrefs[i:i + SHARD])
            print(f"shard {i//SHARD} done={done} rate={done/(time.time()-t0):.0f}/s", flush=True)
asyncio.run(main())
