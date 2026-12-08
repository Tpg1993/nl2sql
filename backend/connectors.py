import os
import importlib.util
from typing import Dict, Any, List, Optional


SUPPORTED_CONNECTORS = {
    "sqlite": {"dialect": "sqlite", "driver": "sqlite3", "package": None},
    "databricks": {"dialect": "databricks", "driver": "databricks-sqlalchemy", "package": "databricks"},
    "postgresql": {"dialect": "postgres", "driver": "psycopg2", "package": "psycopg2"},
    "snowflake": {"dialect": "snowflake", "driver": "snowflake-sqlalchemy", "package": "snowflake"},
    "bigquery": {"dialect": "bigquery", "driver": "sqlalchemy-bigquery", "package": "sqlalchemy_bigquery"},
}


class ConnectorRegistry:
    """Multi-Cloud Lakehouse Federation Connector Registry."""

    def __init__(self) -> None:
        self.connectors: Dict[str, Dict[str, Any]] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.register("db_local_ehr", "sqlite", f"sqlite:///{os.path.join(base_dir, 'ehr_data.db')}")
        self.register("db_local_billing", "sqlite", f"sqlite:///{os.path.join(base_dir, 'ehr_data.db')}")

        if os.environ.get("DATABRICKS_HOST"):
            self.register(
                "db_remote_warehouse",
                "databricks",
                f"databricks://token:***@{(os.environ.get('DATABRICKS_HOST'))}",
            )
        if os.environ.get("POSTGRES_URI"):
            self.register("db_postgres", "postgresql", os.environ["POSTGRES_URI"])
        if os.environ.get("SNOWFLAKE_URI"):
            self.register("db_snowflake", "snowflake", os.environ["SNOWFLAKE_URI"])
        if os.environ.get("BIGQUERY_URI"):
            self.register("db_bigquery", "bigquery", os.environ["BIGQUERY_URI"])

    @staticmethod
    def _is_driver_installed(conn_type: str) -> bool:
        meta = SUPPORTED_CONNECTORS.get(conn_type, {})
        pkg = meta.get("package")
        if not pkg:
            return True
        return importlib.util.find_spec(pkg) is not None

    def register(self, name: str, conn_type: str, uri: str, metadata: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        c_type = conn_type.lower()
        if c_type not in SUPPORTED_CONNECTORS:
            raise ValueError(f"Unsupported connector type '{conn_type}'. Supported: {list(SUPPORTED_CONNECTORS.keys())}")
        entry = {
            "name": name,
            "type": c_type,
            "dialect": SUPPORTED_CONNECTORS[c_type]["dialect"],
            "driver": SUPPORTED_CONNECTORS[c_type]["driver"],
            "driver_installed": self._is_driver_installed(c_type),
            "configured": bool(uri),
            "metadata": metadata or {},
        }
        self.connectors[name] = entry
        return entry

    def list_connectors(self) -> List[Dict[str, Any]]:
        return list(self.connectors.values())

    def get_supported_types(self) -> List[str]:
        return list(SUPPORTED_CONNECTORS.keys())
