"""Unit tests for configuration and helper functions: no running MariaDB server required."""
import os
import re

import pytest

import common


class FakeCursor:
    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, sql):
        self.statements.append(sql)


class FakeConnection:
    def __init__(self):
        self.cur = FakeCursor()

    def cursor(self):
        return self.cur


@pytest.fixture
def clean_environment(monkeypatch):
    """Replace os.environ with a private copy so tests never leak settings."""
    monkeypatch.setattr(os, 'environ', {})
    return os.environ


def test_dotenv_reads_values_and_real_environment_wins(tmp_path, clean_environment):
    env_file = tmp_path / '.env'
    env_file.write_text('# a comment\n\nNEW_KEY="quoted value"\nKEEP=from_file\nnot a setting\n', encoding='utf-8')
    clean_environment['KEEP'] = 'from_environment'
    common._load_dotenv(env_file)
    assert clean_environment['NEW_KEY'] == 'quoted value'
    assert clean_environment['KEEP'] == 'from_environment'


def test_dotenv_missing_file_is_ignored(tmp_path, clean_environment):
    before = dict(clean_environment)
    common._load_dotenv(tmp_path / 'does-not-exist.env')
    assert clean_environment == before


def test_db_config_uses_environment(clean_environment):
    clean_environment.update(MARIADB_ROOT_PASSWORD='secret', MARIADB_PORT='3310',
                             MARIADB_DATABASE='other')
    config = common.db_config()
    assert config['password'] == 'secret'
    assert config['port'] == 3310
    assert config['database'] == 'other'
    assert config['host'] == '127.0.0.1'


def test_db_config_without_database(clean_environment):
    clean_environment['MARIADB_ROOT_PASSWORD'] = 'secret'
    assert 'database' not in common.db_config(with_database=False)


def test_db_config_requires_a_password(clean_environment):
    with pytest.raises(KeyError):
        common.db_config()


def test_connect_passes_the_configuration_to_pymysql(clean_environment, monkeypatch):
    clean_environment['MARIADB_ROOT_PASSWORD'] = 'secret'
    captured = {}
    monkeypatch.setattr(common.pymysql, 'connect', lambda **kwargs: captured.update(kwargs) or 'connection')
    assert common.connect(autocommit=False, connect_timeout=5) == 'connection'
    assert captured['autocommit'] is False
    assert captured['connect_timeout'] == 5
    assert captured['password'] == 'secret'


def test_utc_timestamp_format():
    stamp = common.utc_now_iso()
    assert re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}\+00:00', stamp)


def test_run_sql_file_skips_comments_and_empty_statements(tmp_path):
    sql_file = tmp_path / 'schema.sql'
    sql_file.write_text('-- header\nCREATE TABLE a (id INT);\n-- middle\nINSERT INTO a VALUES (1);\n\n',
                        encoding='utf-8')
    conn = FakeConnection()
    common.run_sql_file(conn, sql_file)
    assert [s.strip() for s in conn.cur.statements] == ['CREATE TABLE a (id INT)', 'INSERT INTO a VALUES (1)']
