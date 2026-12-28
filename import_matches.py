"""CLI d'import des matchs football-data.co.uk (ticket DB-02).

Usage :
    python import_matches.py --season 2025 --file <csv> [--file ...] [--apply]

Sans ``--apply`` : simulation complète (validations + rapport), aucune écriture
persistante (y compris ``import_runs``). Avec ``--apply`` : une transaction par
fichier ; un fichier en échec est intégralement annulé (rollback) et un
``ImportRun`` au statut ``failed`` est enregistré seul.
"""

from __future__ import annotations

import argparse
import sys

from importers.football_data_uk import ImporterError, run_import


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_matches.py",
        description=(
            "Importe des matchs football-data.co.uk (CSV) dans la base Pitchside "
            "pour une saison donnée. Simulation par défaut, écriture avec --apply."
        ),
    )
    parser.add_argument(
        "--season",
        type=int,
        required=True,
        help="Année de début de saison (ex. 2025 pour 2025-2026).",
    )
    parser.add_argument(
        "--file",
        action="append",
        required=True,
        help="Fichier CSV à importer (répétable).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Applique réellement les écritures (sinon simulation sans écriture).",
    )
    parser.add_argument(
        "--allow-host",
        action="store",
        default=None,
        help="Hôte distant autorisé (correspondance exacte, insensible à la casse).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return run_import(
            season=args.season,
            files=args.file,
            apply=args.apply,
            allow_host=args.allow_host,
        )
    except ImporterError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
