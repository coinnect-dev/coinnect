"""Peak RSS of ONE ccxt refresh cycle under a variant (baseline, sem2, sem3, sem4, spot).
usage: python scripts/bench_ccxt_memory.py <variant> <path to src>; talks to the live exchanges, run it by hand, not in CI."""
import asyncio, resource, sys, time, gc, os, importlib
variant = sys.argv[1]; src = sys.argv[2]
sys.path.insert(0, src)
from coinnect.exchanges import ccxt_adapter as A
def rss_mb():
    for l in open('/proc/self/status'):
        if l.startswith('VmRSS'): return int(l.split()[1])/1024
async def main():
    base = rss_mb()
    if variant == 'baseline':
        pass
    elif variant.startswith('sem'):
        n = int(variant[3:]); sem = asyncio.Semaphore(n)
        orig = A.fetch_edges_from_exchange
        async def guarded(name, cfg):
            async with sem: return await orig(name, cfg)
        A.fetch_edges_from_exchange = guarded
    elif variant == 'spot':
        for n, c in A.SUPPORTED_EXCHANGES.items():
            cls = c['class']
            c['class'] = (lambda cls: (lambda p: cls({**p, 'options': {'defaultType': 'spot', 'fetchMarkets': {'types': ['spot']}}})))(cls)
    t = time.time()
    edges = await A.get_all_edges(force_refresh=True)
    dt = time.time() - t
    after = rss_mb()
    import gc; gc.collect()
    try:
        import ctypes; ctypes.CDLL('libc.so.6').malloc_trim(0)
    except Exception: pass
    print(f"{variant}: edges={len(edges)} secs={dt:.1f} start={base:.0f}MB peak={resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024:.0f}MB after={after:.0f}MB trimmed={rss_mb():.0f}MB", flush=True)
asyncio.run(main())
