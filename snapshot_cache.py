"""Process-local cache for complete market-data download batches."""
from __future__ import annotations

from collections import OrderedDict
from threading import RLock

_CACHE = OrderedDict()
_LOCK = RLock()
_MAX_BATCHES = 200


def clear():
    with _LOCK:
        _CACHE.clear()


def install(engine_module) -> None:
    if getattr(engine_module, "_persistent_snapshot_installed", False):
        return

    original_download = engine_module._download_batch
    original_universe = engine_module._download_universe
    original_clear = engine_module.clear_stock_data_cache
    diagnostics = getattr(engine_module, "_DOWNLOAD_DIAGNOSTICS", {})
    diagnostics.setdefault("Yahoo cache lookups", 0)
    diagnostics.setdefault("Yahoo cache hits", 0)
    diagnostics.setdefault("Yahoo cache misses", 0)

    def cached_download(symbols, retries=3, threads=True, period="2y"):
        symbols = list(symbols)
        key = (tuple(symbols), int(retries), bool(threads), str(period))
        label = str(period).strip().upper()
        with _LOCK:
            diagnostics["Yahoo cache lookups"] += 1
            diagnostics[f"Yahoo {label} cache lookups"] = diagnostics.get(f"Yahoo {label} cache lookups", 0) + 1
            if key in _CACHE:
                _CACHE.move_to_end(key)
                diagnostics["Yahoo cache hits"] += 1
                diagnostics[f"Yahoo {label} cache hits"] = diagnostics.get(f"Yahoo {label} cache hits", 0) + 1
                return _CACHE[key]
            diagnostics["Yahoo cache misses"] += 1
            diagnostics[f"Yahoo {label} cache misses"] = diagnostics.get(f"Yahoo {label} cache misses", 0) + 1

        result = original_download(symbols, retries=retries, threads=threads, period=period)
        if len(result) == len(symbols):
            with _LOCK:
                _CACHE[key] = result
                _CACHE.move_to_end(key)
                while len(_CACHE) > _MAX_BATCHES:
                    _CACHE.popitem(last=False)
        return result

    def wrapped_universe(*args, **kwargs):
        if kwargs.get("force_refresh"):
            clear()
        return original_universe(*args, **kwargs)

    def clear_all():
        original_clear()
        clear()

    engine_module._download_batch = cached_download
    engine_module._download_universe = wrapped_universe
    engine_module.clear_stock_data_cache = clear_all
    engine_module._persistent_snapshot_installed = True
