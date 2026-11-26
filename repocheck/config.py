from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    clone_seconds: float = 45
    scan_seconds: float = 20
    clone_bytes: int = 128 * 1024 * 1024
    tree_output_bytes: int = 8 * 1024 * 1024
    tree_entries: int = 10_000
    text_candidates: int = 2_000
    file_bytes: int = 256 * 1024
    total_bytes: int = 16 * 1024 * 1024
    line_chars: int = 8_192
    findings: int = 500
    inventory_items: int = 100
    concurrent_scans: int = 2


DEFAULT_LIMITS = Limits()
