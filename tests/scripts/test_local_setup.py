"""Local schema initialization and opt-in service integration checks."""

import importlib.util
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parents[2]


def load_module(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestMysqlInitialization(unittest.TestCase):
    def test_schema_contains_all_business_tables(self):
        module = load_module("local_mysql_init", "scripts/init_mysql.py")
        statements = module.schema_statements()
        expected = {
            "customers",
            "orders",
            "support_tickets",
            "olist_customers",
            "olist_orders",
            "olist_products",
            "olist_sellers",
            "olist_order_items",
            "olist_order_payments",
            "olist_order_reviews",
            "olist_support_tickets",
            "pending_actions",
            "dataset_metadata",
            "migration_history",
            "consumed_approval_tokens",
            "agent_runs",
            "agent_run_events",
        }
        actual = {sql.split("CREATE TABLE IF NOT EXISTS ")[1].split()[0] for sql in statements}
        self.assertEqual(actual, expected)
        self.assertTrue(all("ENGINE=InnoDB" in sql for sql in statements))

    def test_initialization_seeds_without_deleting_existing_rows(self):
        module = load_module("local_mysql_seed", "scripts/init_mysql.py")
        connection = MagicMock()
        cursor = connection.cursor.return_value.__enter__.return_value
        module.initialize_schema(connection)
        sql = "\n".join(call.args[0] for call in cursor.execute.call_args_list)
        self.assertNotIn("TRUNCATE", sql)
        self.assertNotIn("DELETE", sql)
        self.assertIn("INSERT IGNORE INTO customers", sql)
        rows = cursor.executemany.call_args.args[1]
        self.assertEqual([row[0] for row in rows], ["ORD1001", "ORD1002", "ORD1003"])
        connection.commit.assert_called_once()


class TestLocalIntegrationSelection(unittest.TestCase):
    def setUp(self):
        self.hooks = load_module("local_test_hooks", "tests/conftest.py")

    def test_flag_is_service_integration(self):
        parser = MagicMock()
        self.hooks.pytest_addoption(parser)
        self.assertEqual(parser.addoption.call_args.args[0], "--run-integration")
        self.assertFalse(parser.addoption.call_args.kwargs["default"])

    def test_default_skips_only_live_service_tests(self):
        config = MagicMock()
        config.getoption.return_value = False
        live = MagicMock(keywords={"integration": True})
        unit = MagicMock(keywords={})
        self.hooks.pytest_collection_modifyitems(config, [live, unit])
        config.getoption.assert_called_once_with("--run-integration")
        live.add_marker.assert_called_once()
        unit.add_marker.assert_not_called()

    def test_explicit_flag_does_not_skip(self):
        config = MagicMock()
        config.getoption.return_value = True
        live = MagicMock(keywords={"integration": True})
        self.hooks.pytest_collection_modifyitems(config, [live])
        live.add_marker.assert_not_called()


if __name__ == "__main__":
    unittest.main()
