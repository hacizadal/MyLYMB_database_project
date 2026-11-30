"""count_rows must only accept table names from the experiment registry (no SQL built from free text)."""
import pytest

import run_alter


class FakeCursor:
    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql):
        self.log.append(sql)

    def fetchone(self):
        return (42,)


class FakeConnection:
    def __init__(self):
        self.log = []

    def cursor(self):
        return FakeCursor(self.log)

    def close(self):
        pass


def test_every_registered_table_has_a_count_statement():
    from experiments import CHANGES
    assert {c.table for c in CHANGES.values()} <= set(run_alter.COUNT_SQL)


def test_count_rows_uses_a_fixed_statement_for_a_registered_table(monkeypatch):
    conn = FakeConnection()
    monkeypatch.setattr(run_alter, 'connect', lambda: conn)
    assert run_alter.count_rows('user_table') == 42
    assert conn.log == ['SELECT COUNT(*) FROM user_table']


@pytest.mark.parametrize('name', ['user_table; DROP TABLE orders', 'nonexistent', ''])
def test_count_rows_rejects_unregistered_names(monkeypatch, name):
    conn = FakeConnection()
    monkeypatch.setattr(run_alter, 'connect', lambda: conn)
    with pytest.raises(ValueError):
        run_alter.count_rows(name)
    assert conn.log == []
