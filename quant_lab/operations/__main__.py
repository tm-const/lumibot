"""Offline operator commands. Credentials come only from explicit environment/files."""

import argparse
import json
import os
from contextlib import closing
from pathlib import Path

from quant_lab.operations.backup import create_backup, restore_backup
from quant_lab.operations.locks import StateLease
from quant_lab.terminal.config import secret_value
from quant_lab.terminal.storage import TerminalStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    backup = commands.add_parser("backup", help="Stopped application only; no implicit migration")
    backup.add_argument("--state-dir", type=Path, required=True)
    backup.add_argument("--ledger", type=Path)
    backup.add_argument("--retention-hours", type=int, default=24)
    backup.add_argument("--maximum-mb", type=int, default=64)
    restore = commands.add_parser("restore", help="Restore to a new isolated directory only")
    restore.add_argument("--snapshot", type=Path, required=True)
    restore.add_argument("--destination", type=Path, required=True)
    restore.add_argument("--maximum-mb", type=int, default=64)
    args = parser.parse_args()
    try:
        key = secret_value(os.environ, "QUANT_TERMINAL_BACKUP_KEY")
        if not key:
            raise ValueError("An independent explicit backup credential is required")
        if args.command == "restore":
            result = restore_backup(
                args.snapshot, args.destination, key, maximum_mb=args.maximum_mb
            )
        else:
            import sqlite3

            from quant_lab.terminal.migrations import SCHEMA_VERSION, schema_version

            with StateLease(args.state_dir):
                path = args.state_dir / "terminal.sqlite3"
                if path.is_symlink() or not path.is_file():
                    raise ValueError("Existing terminal state is required")
                with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                    if schema_version(db) != SCHEMA_VERSION:
                        raise ValueError(
                            "Use the matching previous application to back up before upgrading"
                        )
                store = TerminalStore(args.state_dir)
                from quant_lab.research.evidence import EvidenceStore

                store.evidence_maintenance = EvidenceStore(store).purge
                result = create_backup(
                    store,
                    key,
                    retention_hours=args.retention_hours,
                    maximum_mb=args.maximum_mb,
                    ledger=args.ledger,
                )
        print(json.dumps(result, indent=2))
    except Exception:
        # Do not echo private key/path/provider errors from an operator invocation.
        parser.exit(
            1, "Operation failed; check credentials, retention, schema, storage and destination.\n"
        )


if __name__ == "__main__":
    main()
