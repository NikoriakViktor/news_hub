"""Verify a nullable-column migration on a populated, isolated SQLite database."""
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Column, String, create_engine, inspect, select

from session_lab import Base, Story


def main():
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE sources (id INTEGER NOT NULL PRIMARY KEY, name VARCHAR NOT NULL)")
        conn.exec_driver_sql("""
            CREATE TABLE stories (
                id INTEGER NOT NULL PRIMARY KEY,
                url VARCHAR(500) NOT NULL,
                title VARCHAR NOT NULL,
                source_id INTEGER NOT NULL REFERENCES sources(id),
                UNIQUE (url)
            )
        """)
        conn.exec_driver_sql("INSERT INTO sources VALUES (1, 'Редакція')")
        conn.exec_driver_sql("INSERT INTO stories VALUES (1, '/river', 'Рівень води', 1)")
        Base.metadata.create_all(conn)
        assert "summary" not in {c["name"] for c in inspect(conn).get_columns("stories")}
        context = MigrationContext.configure(conn)
        changes = compare_metadata(context, Base.metadata)
        assert len(changes) == 1, changes
        kind, schema, table, column = changes[0]
        assert (kind, table, column.name, column.nullable) == ("add_column", "stories", "summary", True)
        print(kind, table, column.name)
        op = Operations(context)
        op.add_column("stories", Column("summary", String(), nullable=True))
        assert not compare_metadata(context, Base.metadata)
    with engine.connect() as conn:
        row = conn.execute(select(Story.id, Story.title, Story.summary)).one()
        assert tuple(row) == (1, "Рівень води", None)
        print(tuple(row))
    engine.dispose()


if __name__ == "__main__":
    main()
