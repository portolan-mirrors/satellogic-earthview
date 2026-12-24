"""Fetch every publisher STAC item JSON listed by the day catalogs.
Writes shards items/shard-NNNNN.ndjson.gz (50k items each); resumable (skips complete shards)."""
import asyncio, gzip, json, os, sys, time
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
    if os.path.exists(path): return 0
    sem = asyncio.Semaphore(CONC)
    async def one(h):
        async with sem: return await get(sess, h)
    texts = await asyncio.gather(*(one(h) for h in chunk))
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt") as f:
        for t in texts:
            f.write(json.dumps(json.loads(t), separators=(",", ":")) + "\n")
    os.rename(tmp, path)
    return len(chunk)

async def main():
    conn = aiohttp.TCPConnector(limit=CONC, ttl_dns_cache=300)
    async with aiohttp.ClientSession(connector=conn, timeout=aiohttp.ClientTimeout(total=60)) as sess:
        t0 = time.time(); done = 0
        for i in range(0, len(hrefs), SHARD):
            done += await shard(sess, i // SHARD, hrefs[i:i + SHARD])
            print(f"shard {i//SHARD} done={done} rate={done/(time.time()-t0):.0f}/s", flush=True)
asyncio.run(main())
