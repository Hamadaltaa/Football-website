"""CLI de correspondance clubs football-data.org -> clubs locaux (ticket DB-04).

Usage :
    python match_clubs.py --season 2024 --current-season 2025 --out correspondance.csv

Lecture seule en base ; aucun club n'est créé ni modifié.
"""

from __future__ import annotations

import argparse
import os
import re
import sys

from importers import correspondance


def _sanitize_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"

    api_key = os.environ.get("FOOTBALL_DATA_API_KEY") or ""
    if api_key.strip():
        for candidate in {api_key, api_key.strip()}:
            if candidate:
                text = text.replace(candidate, "***")

    database_url = os.environ.get("DATABASE_URL") or ""
    if database_url.strip():
        for candidate in {database_url, database_url.strip()}:
            if candidate:
                text = text.replace(candidate, "***")

    text = re.sub(r"[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s'\"]+", "***", text)
    return text


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="match_clubs.py",
        description=(
            "Propose une correspondance entre les clubs football-data.org et "
            "les clubs locaux (lecture seule, export CSV)."
        ),
    )
    parser.add_argument(
        "--season",
        type=int,
        required=True,
        help="Année de début de la saison à analyser (ex. 2024 pour 2024-2025).",
    )
    parser.add_argument(
        "--current-season",
        type=int,
        required=True,
        help="Année de début de la saison en cours.",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="Chemin du fichier CSV à créer (refusé s'il existe déjà).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        correspondance.run_correspondance(
            args.season,
            args.current_season,
            args.out,
            out_stream=sys.stdout,
            err_stream=sys.stderr,
        )
        return 0
    except Exception as exc:
        print(f"Erreur : {_sanitize_error(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
