import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import server
from database_maintenance import copy_database, verify_database


class DatabaseMaintenanceTests(unittest.TestCase):
    def test_backup_restore_isolated_copy_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "wren.sqlite3"
            backup = root / "backup.sqlite3"
            restored = root / "restored.sqlite3"
            previous_path = server.DB_PATH
            server.DB_PATH = source
            try:
                server.initialize_database()
                connection = server.connect_database()
                try:
                    connection.execute(
                        """
                        INSERT INTO waitlist (
                          id, reference, full_name, email, email_normalized, city,
                          product_interest, updates_consent, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            "fictional-record-id",
                            "WREN-WL-FICTIONAL",
                            "Fictional Backup Visitor",
                            "backup@example.test",
                            "backup@example.test",
                            "Example City",
                            "vehicle",
                            0,
                            "2026-12-02T00:00:00Z",
                        ),
                    )
                finally:
                    connection.close()

                copy_database(source, backup)
                self.assertEqual(verify_database(backup), "ok")
                copy_database(backup, restored)
                self.assertEqual(verify_database(restored), "ok")
                self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
                self.assertEqual(restored.stat().st_mode & 0o777, 0o600)

                with closing(sqlite3.connect(restored)) as connection:
                    restored_name = connection.execute(
                        "SELECT full_name FROM waitlist WHERE reference = ?",
                        ("WREN-WL-FICTIONAL",),
                    ).fetchone()[0]
                self.assertEqual(restored_name, "Fictional Backup Visitor")

                backup.write_bytes(b"preserve existing destination")
                with self.assertRaises(FileExistsError):
                    copy_database(source, backup)
                self.assertEqual(
                    backup.read_bytes(),
                    b"preserve existing destination",
                )
                with closing(sqlite3.connect(source)) as connection:
                    source_count = connection.execute(
                        "SELECT COUNT(*) FROM waitlist"
                    ).fetchone()[0]
                self.assertEqual(source_count, 1)
            finally:
                server.DB_PATH = previous_path


if __name__ == "__main__":
    unittest.main()
