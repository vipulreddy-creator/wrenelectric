"""Create and verify protected SQLite backups without overwriting files."""

from __future__ import annotations

import argparse
import os
import sqlite3
import stat
from pathlib import Path


REQUIRED_TABLES = {"waitlist", "enquiries"}


def verify_database(database_path):
    path = Path(database_path).expanduser()
    if path.is_symlink() or not path.is_file():
        raise FileNotFoundError("Database path must be an existing regular file.")

    connection = sqlite3.connect(str(path), timeout=10)
    try:
        connection.execute("PRAGMA query_only = ON")
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if result != ("ok",):
            raise sqlite3.DatabaseError("SQLite integrity check failed.")
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if not REQUIRED_TABLES.issubset(tables):
            raise sqlite3.DatabaseError("Required WREN lead tables are missing.")
    finally:
        connection.close()
    return "ok"


def copy_database(source_path, destination_path):
    """Copy a consistent SQLite snapshot to a new private file."""
    source = Path(source_path).expanduser()
    destination_input = Path(destination_path).expanduser()
    if source.is_symlink() or not source.is_file():
        raise FileNotFoundError("Source database must be an existing regular file.")

    parent = destination_input.parent.resolve()
    if not parent.is_dir():
        raise FileNotFoundError("Destination directory must already exist.")
    if stat.S_IMODE(parent.stat().st_mode) & 0o077:
        raise PermissionError("Destination directory must be private (mode 0700).")
    destination = parent / destination_input.name
    if destination == source.resolve():
        raise ValueError("Source and destination must be different files.")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("Destination already exists; refusing to overwrite it.")

    descriptor = os.open(
        destination,
        os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0),
        0o600,
    )
    os.close(descriptor)
    created = True
    source_connection = None
    destination_connection = None
    try:
        source_connection = sqlite3.connect(str(source), timeout=10)
        source_connection.execute("PRAGMA query_only = ON")
        destination_connection = sqlite3.connect(str(destination), timeout=10)
        source_connection.backup(destination_connection)
        verify_result = destination_connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()
        if verify_result != ("ok",):
            raise sqlite3.DatabaseError("Backup integrity check failed.")
        tables = {
            row[0]
            for row in destination_connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        if not REQUIRED_TABLES.issubset(tables):
            raise sqlite3.DatabaseError("Required WREN lead tables are missing.")
        destination_connection.close()
        destination_connection = None
        source_connection.close()
        source_connection = None
        os.chmod(destination, 0o600)
        return destination
    except Exception:
        if destination_connection is not None:
            destination_connection.close()
        if source_connection is not None:
            source_connection.close()
        if created:
            destination.unlink(missing_ok=True)
        raise


def main():
    parser = argparse.ArgumentParser(
        description="Create, restore, or verify protected WREN SQLite database files."
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, help_text in (
        ("backup", "Create a consistent backup without overwriting files."),
        ("restore", "Restore a backup to a new database file."),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("source")
        command.add_argument("destination")
    verify = commands.add_parser("verify", help="Run SQLite integrity checks.")
    verify.add_argument("database")
    arguments = parser.parse_args()

    try:
        if arguments.command == "verify":
            verify_database(arguments.database)
            print("SQLite integrity check passed.")
        else:
            destination = copy_database(arguments.source, arguments.destination)
            print(f"Verified database copy created: {destination}")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
