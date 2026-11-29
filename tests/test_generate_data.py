"""Unit tests for the synthetic data generator: no running MariaDB server required."""
import random

import pytest

import generate_data as gen


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql):
        self.conn.statements.append(sql)

    def fetchone(self):
        return self.conn.answers.pop(0)

    def executemany(self, sql, batch):
        self.conn.batches.append(list(batch))


class FakeConnection:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.statements = []
        self.batches = []
        self.commits = 0

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def autocommit(self, _value):
        pass


def test_user_rows_are_reproducible():
    assert gen.user_row(random.Random(5), 7) == gen.user_row(random.Random(5), 7)


def test_user_rows_fit_the_schema():
    rng = random.Random(1)
    for n in range(1, 3000):
        row = gen.user_row(rng, n)
        assert len(row[4]) <= 30        # email_address is VARCHAR(30)
        assert len(row[5]) <= 25        # phone_number is VARCHAR(25)
        assert row[7] == f'user_{n}'    # username is unique per row


def test_order_rows_stay_inside_the_requested_user_range():
    rng = random.Random(2)
    for _ in range(500):
        user_id, total, status, _created = gen.order_row(rng, 10, 20)
        assert 10 <= user_id <= 20
        assert 1 <= total <= 2000
        assert status in gen.STATUSES


def test_insert_batched_commits_once_per_batch(capsys):
    conn = FakeConnection()
    gen.insert_batched(conn, 'INSERT ...', iter(range(12)), 12, 5, 'test')
    assert [len(batch) for batch in conn.batches] == [5, 5, 2]
    assert conn.commits == 3
    assert 'inserted 12 rows' in capsys.readouterr().out


def test_populate_refuses_a_table_that_is_not_empty():
    conn = FakeConnection(answers=[(5,)])
    with pytest.raises(SystemExit) as error:
        gen.populate(conn, rows=10)
    assert 'not empty' in str(error.value)


def test_populate_refuses_orders_without_users():
    conn = FakeConnection(answers=[(0,), (None, None)])
    with pytest.raises(SystemExit) as error:
        gen.populate(conn, rows=0, orders_rows=5)
    assert 'generate users first' in str(error.value)


def test_populate_truncates_when_asked():
    conn = FakeConnection(answers=[(0,)])
    gen.populate(conn, rows=0, truncate=True)
    assert 'TRUNCATE TABLE user_table' in conn.statements
    assert 'TRUNCATE TABLE orders' in conn.statements
