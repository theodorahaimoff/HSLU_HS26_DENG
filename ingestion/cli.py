"""Command-line helpers shared by the scripts that work on one operating day."""
import argparse
from datetime import date

TARGETS = ("postgres", "gcs")


def _parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--date", required=True, type=date.fromisoformat,
                        help="operating day to process, e.g. 2026-10-08")
    return parser


def operating_day_argument(description: str) -> date:
    """Parse --date YYYY-MM-DD. Kestra passes the day; scripts never use the machine's date (D11)."""
    return _parser(description).parse_args().date


def day_and_target_arguments(description: str) -> tuple[date, str]:
    """Parse --date and --target. postgres = local development path (default), gcs = cloud path (D17)."""
    parser = _parser(description)
    parser.add_argument("--target", choices=TARGETS, default="postgres",
                        help="where to write: the local PostgreSQL (default) or the GCS data lake")
    args = parser.parse_args()
    return args.date, args.target


def target_argument(description: str) -> str:
    """Parse --target for scripts that don't work on one day (the stop list)."""
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--target", choices=TARGETS, default="postgres",
                        help="where to write: the local PostgreSQL (default) or the GCS data lake")
    return parser.parse_args().target
