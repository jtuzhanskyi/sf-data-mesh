from pathlib import Path

from pydantic import ValidationError

from .model import load


def lint(paths: list[Path]) -> list[str]:
    errors: list[str] = []
    for p in paths:
        p = Path(p)
        try:
            c = load(p)
        except (ValidationError, ValueError, OSError) as e:
            errors.append(f"{p}: invalid contract: {e}")
            continue
        names = [col.name for col in c.columns]
        for n in sorted({n for n in names if names.count(n) > 1}):
            errors.append(f"{p}: duplicate column {n}")
        if c.domain.lower() != p.parent.name.lower():
            errors.append(f"{p}: domain {c.domain} does not match parent folder {p.parent.name}")
        if not c.object.startswith(f"{c.domain}_DB.PRODUCT."):
            errors.append(f"{p}: object {c.object} is not under {c.domain}_DB.PRODUCT")
        for r in c.quality:
            for col in r.referenced_columns():
                if col not in names:
                    errors.append(f"{p}: quality rule {r.metric} references unknown column {col}")
    return errors
