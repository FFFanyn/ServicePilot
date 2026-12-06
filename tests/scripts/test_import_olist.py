"""CSV-to-MySQL transaction and data conversion tests; no live database needed."""

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import pandas as pd

SPEC = importlib.util.spec_from_file_location(
    "import_olist_under_test", Path(__file__).resolve().parents[2] / "scripts/import_olist.py"
)
import_olist = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(import_olist)


class TestMysqlImport(unittest.TestCase):
    def setUp(self):
        self.prepared = {
            table: pd.DataFrame({"id": [1], "optional": [np.nan]})
            for table in import_olist.MYSQL_IMPORT_TABLES
        }
        self.expected = {table: 1 for table in self.prepared}
        self.report = {
            "counts": self.expected,
            "orphan_items": 0,
            "duplicate_aliases": 0,
            "demo_orders": [],
        }
        self.connection = MagicMock()
        self.cursor = self.connection.cursor.return_value.__enter__.return_value
        self.cursor.fetchone.side_effect = [{"acquired": 1}, None]
        self.schema = patch.object(import_olist, "_validate_mysql_schema")
        self.schema.start()
        self.addCleanup(self.schema.stop)
        self.counts = patch.object(
            import_olist,
            "_mysql_counts",
            return_value={table: 0 for table in self.prepared},
        )
        self.mock_counts = self.counts.start()
        self.addCleanup(self.counts.stop)
        self.quality = patch.object(import_olist, "_mysql_quality_report", return_value=self.report)
        self.mock_quality = self.quality.start()
        self.addCleanup(self.quality.stop)

    def run_import(self, **kwargs):
        return import_olist._write_mysql_database(
            self.connection,
            "ecommerce_support",
            self.prepared,
            {"order_count": 1},
            "fingerprint",
            **kwargs,
        )

    def test_parent_order_null_conversion_and_single_commit(self):
        result = self.run_import(batch_size=1)
        inserts = [
            call.args
            for call in self.cursor.executemany.call_args_list
            if "dataset_metadata" not in call.args[0]
        ]
        self.assertEqual(len(inserts), 7)
        for (statement, rows), table in zip(inserts, import_olist.MYSQL_IMPORT_TABLES):
            self.assertIn(table, statement)
            self.assertIn("%s", statement)
            self.assertEqual(rows, [(1, None)])
        self.connection.commit.assert_called_once()
        self.connection.rollback.assert_not_called()
        self.assertFalse(result["skipped"])
        self.assertTrue(
            any("RELEASE_LOCK" in c.args[0] for c in self.cursor.execute.call_args_list)
        )

    def test_partial_batch_failure_rolls_back_and_releases_lock(self):
        self.cursor.executemany.side_effect = [None, RuntimeError("batch failed")]
        with self.assertRaisesRegex(RuntimeError, "batch failed"):
            self.run_import()
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()
        self.assertTrue(
            any("RELEASE_LOCK" in c.args[0] for c in self.cursor.execute.call_args_list)
        )

    def test_existing_data_refused_without_force(self):
        self.mock_counts.return_value = self.expected
        with self.assertRaises(FileExistsError):
            self.run_import()
        self.cursor.executemany.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_same_snapshot_skips_without_writing(self):
        self.mock_counts.return_value = self.expected
        self.cursor.fetchone.side_effect = [{"acquired": 1}, {"source_sha256": "fingerprint"}]
        self.assertTrue(self.run_import()["skipped"])
        self.cursor.executemany.assert_not_called()
        self.connection.commit.assert_not_called()

    def test_force_protects_existing_tickets(self):
        self.mock_counts.return_value = self.expected
        self.cursor.fetchone.side_effect = [{"acquired": 1}, None, {"count": 1}]
        with self.assertRaisesRegex(RuntimeError, "客服工单"):
            self.run_import(force=True)
        self.assertFalse(any("DELETE" in c.args[0] for c in self.cursor.execute.call_args_list))
        self.cursor.executemany.assert_not_called()

    def test_force_deletes_children_first_and_keeps_unrelated_tables(self):
        self.mock_counts.return_value = self.expected
        self.cursor.fetchone.side_effect = [{"acquired": 1}, None, {"count": 0}]
        self.run_import(force=True)
        deleted = [
            c.args[0] for c in self.cursor.execute.call_args_list if c.args[0].startswith("DELETE")
        ]
        self.assertEqual(
            [sql.split()[-1].strip(chr(96)) for sql in deleted],
            list(reversed(import_olist.MYSQL_IMPORT_TABLES)),
        )
        self.assertFalse(any("TRUNCATE" in c.args[0] for c in self.cursor.execute.call_args_list))
        self.connection.commit.assert_called_once()

    def test_quality_failure_does_not_commit(self):
        self.mock_quality.return_value = {**self.report, "orphan_items": 1}
        with self.assertRaisesRegex(RuntimeError, "质量校验失败"):
            self.run_import()
        self.connection.commit.assert_not_called()
        self.connection.rollback.assert_called_once()

    def test_concurrent_import_lock_is_required(self):
        self.cursor.fetchone.side_effect = [{"acquired": 0}]
        with self.assertRaisesRegex(RuntimeError, "正在运行"):
            self.run_import()
        self.connection.begin.assert_not_called()
        self.cursor.executemany.assert_not_called()

    def test_mysql_values_preserve_zero_padded_credentials(self):
        for value in (None, np.nan, pd.NA, pd.NaT):
            self.assertIsNone(import_olist._mysql_value(value))
        self.assertEqual(import_olist._mysql_value(np.int64(7)), 7)
        self.assertIs(type(import_olist._mysql_value(np.int64(7))), int)
        self.assertEqual(import_olist._mysql_value("0037"), "0037")

    def test_invalid_batch_size_is_rejected_before_access(self):
        with self.assertRaises(ValueError):
            self.run_import(batch_size=0)
        self.connection.begin.assert_not_called()


class TestSchemaValidation(unittest.TestCase):
    def test_missing_table_is_rejected(self):
        connection = MagicMock()
        connection.cursor.return_value.__enter__.return_value.fetchall.return_value = []
        prepared = {t: pd.DataFrame({"id": [1]}) for t in import_olist.MYSQL_IMPORT_TABLES}
        with self.assertRaisesRegex(ValueError, "缺少表"):
            import_olist._validate_mysql_schema(connection, "ecommerce_support", prepared)

    def test_nontransactional_engine_is_rejected(self):
        connection = MagicMock()
        prepared = {t: pd.DataFrame({"id": [1]}) for t in import_olist.MYSQL_IMPORT_TABLES}
        names = list(prepared) + ["dataset_metadata", "migration_history", "olist_support_tickets"]
        connection.cursor.return_value.__enter__.return_value.fetchall.return_value = [
            {"table_name": name, "engine": "MyISAM"} for name in names
        ]
        with self.assertRaisesRegex(ValueError, "InnoDB"):
            import_olist._validate_mysql_schema(connection, "ecommerce_support", prepared)


class TestFingerprint(unittest.TestCase):
    def test_content_and_limit_change_fingerprint(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory)
            for filename in import_olist.REQUIRED_FILES.values():
                (source / filename).write_text("id\n1\n", encoding="utf8")
            first = import_olist._source_fingerprint(source, None)
            self.assertEqual(first, import_olist._source_fingerprint(source, None))
            self.assertNotEqual(first, import_olist._source_fingerprint(source, 1))
            changed_file = source / next(iter(import_olist.REQUIRED_FILES.values()))
            changed_file.write_text("id\n2\n", encoding="utf8")
            self.assertNotEqual(first, import_olist._source_fingerprint(source, None))


if __name__ == "__main__":
    unittest.main()
