"""Database tools integration tests using SQLite."""

import tempfile
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from marsagent.models.schemas import DataSourceConfig
from marsagent.tools.db_tools import DatabaseManager
from marsagent.utils.exceptions import DataSourceNotFoundError, QueryExecutionError


@pytest.fixture
def sqlite_db():
    """Create a temporary SQLite database with test data."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    engine = create_engine(f"sqlite:///{db_path}")
    with engine.connect() as conn:
        conn.execute(text("""
            CREATE TABLE employees (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                department TEXT,
                salary REAL
            )
        """))
        conn.execute(text("""
            INSERT INTO employees (name, department, salary) VALUES
            ('Alice', 'Engineering', 80000),
            ('Bob', 'Engineering', 75000),
            ('Charlie', 'Marketing', 65000),
            ('Diana', 'Marketing', 70000),
            ('Eve', 'Sales', 60000)
        """))
        conn.execute(text("""
            CREATE TABLE departments (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                budget REAL
            )
        """))
        conn.execute(text("""
            INSERT INTO departments (name, budget) VALUES
            ('Engineering', 500000),
            ('Marketing', 300000),
            ('Sales', 200000)
        """))
        conn.commit()
    engine.dispose()

    yield db_path

    Path(db_path).unlink(missing_ok=True)


@pytest.fixture
def db_manager(sqlite_db):
    """Create a DatabaseManager with the test SQLite database."""
    mgr = DatabaseManager()
    config = DataSourceConfig(
        id="test_sqlite",
        name="Test SQLite",
        type="sqlite",
        connection_url=f"sqlite:///{sqlite_db}",
    )
    mgr.add_datasource(config)
    yield mgr
    mgr.close_all()


class TestDatabaseManager:
    def test_add_and_list(self, db_manager):
        sources = db_manager.list_datasources()
        assert len(sources) == 1
        assert sources[0].id == "test_sqlite"

    def test_get_engine(self, db_manager):
        engine = db_manager.get_engine("test_sqlite")
        assert engine is not None

    def test_get_nonexistent_raises(self, db_manager):
        with pytest.raises(DataSourceNotFoundError):
            db_manager.get_engine("nonexistent")

    def test_remove_datasource(self, sqlite_db):
        mgr = DatabaseManager()
        config = DataSourceConfig(
            id="removable",
            name="Removable",
            type="sqlite",
            connection_url=f"sqlite:///{sqlite_db}",
        )
        mgr.add_datasource(config)
        mgr.remove_datasource("removable")
        with pytest.raises(DataSourceNotFoundError):
            mgr.get_engine("removable")

    def test_test_connection(self, db_manager):
        assert db_manager.test_connection("test_sqlite") is True

    def test_test_connection_nonexistent(self, db_manager):
        assert db_manager.test_connection("nonexistent") is False


class TestSchemaDiscovery:
    def test_get_schema(self, db_manager):
        schema = db_manager.get_schema("test_sqlite")
        table_names = [t["name"] for t in schema["tables"]]
        assert "employees" in table_names
        assert "departments" in table_names

    def test_schema_columns(self, db_manager):
        schema = db_manager.get_schema("test_sqlite")
        emp_table = next(t for t in schema["tables"] if t["name"] == "employees")
        col_names = [c["name"] for c in emp_table["columns"]]
        assert "id" in col_names
        assert "name" in col_names
        assert "salary" in col_names

    def test_get_schema_text(self, db_manager):
        text = db_manager.get_schema_text("test_sqlite")
        assert "employees" in text
        assert "departments" in text
        assert "salary" in text

    def test_included_tables_filter(self, sqlite_db):
        mgr = DatabaseManager()
        config = DataSourceConfig(
            id="filtered",
            name="Filtered",
            type="sqlite",
            connection_url=f"sqlite:///{sqlite_db}",
            included_tables=["employees"],
        )
        mgr.add_datasource(config)
        schema = mgr.get_schema("filtered")
        table_names = [t["name"] for t in schema["tables"]]
        assert "employees" in table_names
        assert "departments" not in table_names
        mgr.close_all()


class TestQueryExecution:
    def test_select_query(self, db_manager):
        result = db_manager.execute_query("test_sqlite", "SELECT * FROM employees")
        assert result["row_count"] == 5
        assert "name" in result["columns"]
        assert len(result["rows"]) == 5

    def test_aggregate_query(self, db_manager):
        result = db_manager.execute_query(
            "test_sqlite",
            "SELECT department, AVG(salary) as avg_salary FROM employees GROUP BY department",
        )
        assert result["row_count"] == 3
        assert "avg_salary" in result["columns"]

    def test_max_rows_limit(self, db_manager):
        result = db_manager.execute_query("test_sqlite", "SELECT * FROM employees", max_rows=2)
        assert result["row_count"] == 2
        assert result["truncated"] is True

    def test_read_only_blocks_dangerous_sql(self, sqlite_db):
        mgr = DatabaseManager()
        config = DataSourceConfig(
            id="readonly",
            name="Readonly",
            type="sqlite",
            connection_url=f"sqlite:///{sqlite_db}",
            read_only=True,
        )
        mgr.add_datasource(config)
        with pytest.raises(QueryExecutionError):
            mgr.execute_query("readonly", "DROP TABLE employees")
        mgr.close_all()

    def test_dangerous_sql_blocked_for_all_datasources(self, db_manager):
        """任何数据源均拒绝危险 SQL，不依赖 read_only（task-013）。"""
        with pytest.raises(QueryExecutionError) as exc_info:
            db_manager.execute_query("test_sqlite", "DELETE FROM employees")
        assert "危险" in str(exc_info.value) or "禁止" in str(exc_info.value)
        with pytest.raises(QueryExecutionError):
            db_manager.execute_query("test_sqlite", "SELECT 1; DROP TABLE employees")

    def test_invalid_sql_raises(self, db_manager):
        with pytest.raises(QueryExecutionError):
            db_manager.execute_query("test_sqlite", "SELECT * FROM nonexistent_table")

    def test_parameterized_query(self, db_manager):
        result = db_manager.execute_query(
            "test_sqlite",
            "SELECT * FROM employees WHERE department = :dept",
            params={"dept": "Engineering"},
        )
        assert result["row_count"] == 2
        for row in result["rows"]:
            assert row["department"] == "Engineering"
