"""
Command-line interface for terramap.

    python -m terramap fetch [REGION ...] [--quality high|low] [--all]
    python -m terramap cache --info
    python -m terramap cache --clear [REGION]
"""
from __future__ import annotations

import argparse
import sys

from . import cache as _cache


def _fmt_bytes(n: int) -> str:
    f = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if f < 1024:
            return f"{f:.1f} {unit}"
        f /= 1024
    return f"{f:.1f} TB"


def _cmd_fetch(args) -> int:
    quality = args.quality
    if args.all:
        # Read manifest for all regions at the requested quality.
        manifest = _cache._load_manifest()
        regions = sorted({
            key.rsplit("-", 1)[0]
            for key in manifest.get("entries", {})
            if key.endswith(f"-{quality}")
        })
        if not regions:
            print(f"No '{quality}' regions in the packaged manifest.", file=sys.stderr)
            return 1
    else:
        regions = args.regions
        if not regions:
            print("Specify at least one region, or pass --all.", file=sys.stderr)
            return 2

    for region in regions:
        print(f"→ {region} ({quality})")
        try:
            paths = _cache.fetch_terrain(region, quality=quality)
        except _cache.NetworkRequiredError as e:
            print(f"  {e}", file=sys.stderr)
            return 1
        if paths.dir is None:
            print("  (procedural — no assets fetched)")
        else:
            print(f"  cached at {paths.dir}")
    return 0


def _cmd_cache(args) -> int:
    if args.info:
        rows = _cache.cache_info()
        if not rows:
            print("(nothing cached)")
            return 0
        total = 0
        for key, size in rows:
            print(f"  {key:24s}  {_fmt_bytes(size)}")
            total += size
        print(f"  {'total':24s}  {_fmt_bytes(total)}")
        return 0
    if args.clear is not None:
        target = args.clear or None
        freed = _cache.cache_clear(target)
        scope = target or "all regions"
        print(f"Cleared {scope}, freed {_fmt_bytes(freed)}.")
        return 0
    print("Pass --info or --clear [REGION].", file=sys.stderr)
    return 2


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="terramap")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fetch = sub.add_parser("fetch", help="Download pre-baked terrain into the cache.")
    p_fetch.add_argument("regions", nargs="*", help="Region keys (e.g. europe germany).")
    p_fetch.add_argument("--quality", choices=("high", "low"), default="high")
    p_fetch.add_argument("--all", action="store_true",
                         help="Fetch every region in the manifest at the chosen quality.")
    p_fetch.set_defaults(func=_cmd_fetch)

    p_cache = sub.add_parser("cache", help="Inspect or clear the local cache.")
    g = p_cache.add_mutually_exclusive_group(required=True)
    g.add_argument("--info", action="store_true", help="List cached regions and sizes.")
    g.add_argument("--clear", nargs="?", const="", metavar="REGION",
                   help="Clear cached terrain (all regions, or just REGION).")
    p_cache.set_defaults(func=_cmd_cache)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
