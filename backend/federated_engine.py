import importlib.util
import sqlite3
from typing import List, Dict, Any, Tuple


class FederatedComputeEngine:
    """High-throughput in-memory relational compute engine for Lakehouse Federation.

    Uses DuckDB when installed (`duckdb` package), with an automatic SQLite in-memory
    relational engine fallback supporting SQL joins, GROUP BY, window functions, and ORDER BY.
    """

    def __init__(self) -> None:
        self.has_duckdb = importlib.util.find_spec("duckdb") is not None
        self.engine_name = "duckdb" if self.has_duckdb else "sqlite_memory"

    def execute_relational_join(
        self,
        tables_data: Dict[str, Tuple[List[str], List[Tuple[Any, ...]]]],
        join_sql: str,
    ) -> List[Tuple[Any, ...]]:
        """Loads heterogeneous sub-query result sets as virtual tables and runs relational SQL."""
        if self.has_duckdb:
            import duckdb  # type: ignore
            con = duckdb.connect(database=":memory:")
            try:
                for tbl_name, (cols, rows) in tables_data.items():
                    col_defs = ", ".join(f'"{c}" VARCHAR' for c in cols)
                    con.execute(f'CREATE TABLE "{tbl_name}" ({col_defs})')
                    if rows:
                        placeholders = ", ".join(["?"] * len(cols))
                        con.executemany(f'INSERT INTO "{tbl_name}" VALUES ({placeholders})', rows)
                return con.execute(join_sql).fetchall()
            finally:
                con.close()

        con = sqlite3.connect(":memory:")
        try:
            for tbl_name, (cols, rows) in tables_data.items():
                col_defs = ", ".join(f'"{c}" TEXT' for c in cols)
                con.execute(f'CREATE TABLE "{tbl_name}" ({col_defs})')
                if rows:
                    placeholders = ", ".join(["?"] * len(cols))
                    con.executemany(
                        f'INSERT INTO "{tbl_name}" VALUES ({placeholders})',
                        [tuple(r) for r in rows],
                    )
            return con.execute(join_sql).fetchall()
        finally:
            con.close()
