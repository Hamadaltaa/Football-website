"""CLI d'import des matchs openfootball (JSON locaux, ticket DB-06).

Usage :
    python import_openfootball.py --season 2025 --source-commit <hash>
        --file <json> [--file ...] [--apply] [--allow-host <hôte>]

Sans ``--apply`` : simulation complète (validations + rapport), aucune écriture
persistante (y compris ``import_runs``). Avec ``--apply`` : une transaction par
fichier ; un fichier en échec est intégralement annulé (rollback) et un
``ImportRun`` au statut ``failed`` est enregistré seul.
"""

from __future__ import annotations

import argparse
import sys

from importers.openfootball import ImporterError, run_import


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="import_openfootball.py",
        description=(
            "Importe des matchs openfootball (JSON) dans la base Pitchside "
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
        "--source-commit",
        required=True,
        help="Hash du commit source des fichiers openfootball importés.",
    )
    parser.add_argument(
        "--file",
        action="append",
        required=True,
        help="Fichier JSON openfootball à importer (répétable).",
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
            source_commit=args.source_commit,
            apply=args.apply,
            allow_host=args.allow_host,
        )
    except ImporterError as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
