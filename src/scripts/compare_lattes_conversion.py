"""Local check of the Lattes API conversion against old-format payloads
(spec 043, research R10, SC-002).

Reads the converted curricula from the bundles in ``cache/lattes_api`` and the
scriptLattes-era JSON files of a folder, and prints COUNTS per area: equal
items, items only in the old payload and items only in the new one. The
differences listed in research R8 are expected; anything else is for a human.

Local only. It writes nothing under ``data/exports`` or ``data/reports`` and
prints curriculum values only with ``--show`` (never run that in CI).

Usage:
  python -m src.scripts.compare_lattes_conversion --old <folder-with-old-json>
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from src.core.logic.lattes_api_converter import convert_bundle
from src.core.logic.lattes_bundle import is_curriculum_bundle, read_bundle

_ID = re.compile(r"(\d{16})\.json$")


def _items(doc: dict, *path: str) -> List[dict]:
    node: Any = doc
    for key in path:
        node = (node or {}).get(key) if isinstance(node, dict) else None
    return [i for i in (node or []) if isinstance(i, dict)]


def _orientations(doc: dict) -> List[dict]:
    items = []
    for status in ("concluidas", "em_andamento"):
        for bucket, rows in ((doc.get("orientacoes") or {}).get(status) or {}).items():
            items.extend(
                {**row, "_status": status, "_bucket": bucket}
                for row in rows
                if isinstance(row, dict)
            )
    return items


# area -> (items getter, key of one item)
AREAS: Dict[str, Tuple[Callable[[dict], List[dict]], Callable[[dict], tuple]]] = {
    "formacao_academica": (
        lambda d: _items(d, "formacao_academica"),
        lambda i: (i.get("tipo"), i.get("ano_inicio"), i.get("ano_conclusao")),
    ),
    "projetos_pesquisa": (
        lambda d: _items(d, "projetos_pesquisa"),
        lambda i: (i.get("nome"), i.get("ano_inicio")),
    ),
    "projetos_extensao": (
        lambda d: _items(d, "projetos_extensao"),
        lambda i: (i.get("nome"), i.get("ano_inicio")),
    ),
    "projetos_desenvolvimento": (
        lambda d: _items(d, "projetos_desenvolvimento"),
        lambda i: (i.get("nome"), i.get("ano_inicio")),
    ),
    "artigos_periodicos": (
        lambda d: _items(d, "producao_bibliografica", "artigos_periodicos"),
        lambda i: (i.get("titulo"), i.get("ano")),
    ),
    "trabalhos_completos": (
        lambda d: _items(d, "producao_bibliografica", "trabalhos_completos_congressos"),
        lambda i: (i.get("titulo"), i.get("ano")),
    ),
    "orientacoes": (
        _orientations,
        lambda i: (
            i.get("_status"),
            i.get("_bucket"),
            i.get("titulo"),
            i.get("orientando"),
            i.get("ano_inicio"),
            i.get("instituicao"),
        ),
    ),
    "premios_titulos": (
        lambda d: _items(d, "premios_titulos"),
        lambda i: (i.get("descricao"), i.get("ano")),
    ),
    "idiomas": (
        lambda d: _items(d, "idiomas"),
        lambda i: (i.get("nome"), i.get("compreende"), i.get("fala")),
    ),
    "areas_de_atuacao": (
        lambda d: _items(d, "areas_de_atuacao"),
        lambda i: (i.get("grande_area"), i.get("area"), i.get("subarea")),
    ),
}

PERSONAL_KEYS = ("nome_completo", "texto_resumo", "id_lattes", "nome_citacoes", "url")


def _norm(value: Any) -> Any:
    return " ".join(value.split()).casefold() if isinstance(value, str) else value


def _norm_key(key: tuple) -> tuple:
    return tuple(_norm(part) for part in key)


def _date(doc: dict) -> Tuple[int, int, int]:
    text = (doc.get("informacoes_pessoais") or {}).get("atualizacao_cv") or ""
    match = re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", text)
    return (int(match[3]), int(match[2]), int(match[1])) if match else (0, 0, 0)


def compare_documents(
    old: dict, new: dict, show: Optional[List[str]] = None
) -> Dict[str, Dict[str, int]]:
    """Counts per area: ``equal``, ``only_old``, ``only_new``. ``show``, when
    given, collects readable differences (``--show`` only)."""
    result: Dict[str, Dict[str, int]] = {}
    old_info = old.get("informacoes_pessoais") or {}
    new_info = new.get("informacoes_pessoais") or {}
    personal = [
        k for k in PERSONAL_KEYS if _norm(old_info.get(k)) == _norm(new_info.get(k))
    ]
    result["informacoes_pessoais"] = {
        "equal": len(personal),
        "only_old": len(PERSONAL_KEYS) - len(personal),
        "only_new": 0,
    }
    for area, (getter, key) in AREAS.items():
        old_keys = [_norm_key(key(i)) for i in getter(old)]
        new_keys = [_norm_key(key(i)) for i in getter(new)]
        remaining = list(new_keys)
        equal = 0
        only_old = []
        for item in old_keys:
            if item in remaining:
                remaining.remove(item)
                equal += 1
            else:
                only_old.append(item)
        result[area] = {
            "equal": equal,
            "only_old": len(only_old),
            "only_new": len(remaining),
        }
        if show is not None:
            show.extend(f"{area} only old: {k}" for k in only_old)
            show.extend(f"{area} only new: {k}" for k in remaining)
    return result


def _old_files(folder: Path) -> Dict[str, Path]:
    files = {}
    for path in sorted(folder.glob("*.json")):
        match = _ID.search(path.name)
        if match:
            files[match[1]] = path
    return files


def run(cache: Path, old_folder: Path, show: bool = False, out=None) -> int:
    out = out or sys.stdout
    old_files = _old_files(old_folder)
    totals: Dict[str, Dict[str, int]] = {}
    compared = edited = missing = 0
    lines: List[str] = []
    for lattes_id, old_path in old_files.items():
        bundle_path = cache / lattes_id
        if not bundle_path.exists() or not is_curriculum_bundle(bundle_path, lattes_id):
            missing += 1
            continue
        new = convert_bundle(read_bundle(bundle_path))
        old = json.loads(old_path.read_text(encoding="utf-8"))
        if _date(new) > _date(old):  # the CV was edited since: not a conversion issue
            edited += 1
            continue
        compared += 1
        counts = compare_documents(old, new, lines if show else None)
        for area, values in counts.items():
            bucket = totals.setdefault(area, {"equal": 0, "only_old": 0, "only_new": 0})
            for name, number in values.items():
                bucket[name] += number
    print(
        f"curricula compared={compared} edited_since={edited} "
        f"without_new_bundle={missing}",
        file=out,
    )
    for area, values in totals.items():
        print(
            f"{area}: equal={values['equal']} only_old={values['only_old']} "
            f"only_new={values['only_new']}",
            file=out,
        )
    if show:
        for line in lines:
            print(line, file=out)
    return 0


def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--cache", default="cache/lattes_api", type=Path)
    parser.add_argument(
        "--old", required=True, type=Path, help="folder of old JSON files"
    )
    parser.add_argument("--show", action="store_true", help="print values (local only)")
    args = parser.parse_args(list(argv) if argv is not None else None)
    return run(args.cache, args.old, show=args.show)


if __name__ == "__main__":
    raise SystemExit(main())
