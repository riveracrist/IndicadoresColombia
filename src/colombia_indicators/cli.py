from __future__ import annotations

import argparse
import logging
import sys

from colombia_indicators.config import Settings, configure_logging
from colombia_indicators.jobs import backfill_ipc, collect_actions, collect_ipc, collect_trm, create_store
from colombia_indicators.reports.weekly import generate_weekly_report

LOGGER = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Recopilación de indicadores oficiales de Colombia")
    subparsers = parser.add_subparsers(dest="command", required=True)
    run_parser = subparsers.add_parser("run", help="Ejecuta recolección de indicadores")
    run_parser.add_argument("indicator", choices=("trm", "actions", "ipc", "all"))
    backfill_parser = subparsers.add_parser("backfill", help="Carga históricos oficiales iniciales")
    backfill_parser.add_argument("indicator", choices=("ipc",))
    subparsers.add_parser("report", help="Genera el informe semanal a partir de los históricos")
    subparsers.add_parser("auth", help="Autoriza OAuth institucional y comprueba la carpeta de Drive")
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env()
        store = create_store(settings)
        if args.command == "backfill":
            backfill_ipc(settings, store)
            return 0
        if args.command == "auth":
            if not hasattr(store, "verify_folder"):
                raise ValueError("Configura OAuth y GOOGLE_DRIVE_FOLDER_ID para autorizar Google Drive")
            folder_name = store.verify_folder()
            LOGGER.info("OAuth autorizado; carpeta de Drive accesible para escritura: %s", folder_name)
            return 0
        if args.command == "report":
            generate_weekly_report(store, settings.report_dir)
            return 0
        jobs = {
            "trm": collect_trm,
            "actions": collect_actions,
            "ipc": collect_ipc,
        }
        selected = jobs.items() if args.indicator == "all" else [(args.indicator, jobs[args.indicator])]
        for name, job in selected:
            LOGGER.info("Iniciando tarea %s", name)
            job(settings, store)
        if args.indicator == "all":
            generate_weekly_report(store, settings.report_dir)
        return 0
    except Exception:
        LOGGER.exception("La ejecución terminó con error")
        return 1


if __name__ == "__main__":
    sys.exit(main())
