"""Unit tests for check_workload.py: it counts workload statements that overlap each ALTER."""
import csv
import sys

import pytest

import check_workload


def write_csv(path, header, rows):
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def make_sweep(tmp_path):
    """Run 1 has a workload file (2 statements inside the ALTER, 1 failed). Run 2 has none."""
    write_csv(tmp_path / 'alter_results.csv',
              ['change', 'requested_algorithm', 'workload_csv', 'started_at_utc', 'ended_at_utc'],
              [['add-index', 'inplace', 'workload_a.csv', '2026-01-01T00:00:10+00:00', '2026-01-01T00:00:20+00:00'],
               ['add-index', 'copy', 'workload_missing.csv', '2026-01-01T00:00:10+00:00', '2026-01-01T00:00:20Z']])
    write_csv(tmp_path / 'workload_a.csv', ['timestamp_utc', 'status'],
              [['2026-01-01T00:00:05+00:00', 'success'],   # before the ALTER
               ['2026-01-01T00:00:12+00:00', 'success'],   # during
               ['2026-01-01T00:00:15+00:00', 'error'],     # during, failed
               ['not a time', 'success'],                  # unreadable row is skipped
               ['2026-01-01T00:00:30+00:00', 'success']])  # after
    return tmp_path


def test_parse_time_accepts_z_suffix():
    assert check_workload.parse_time('2026-01-01T00:00:00Z') == check_workload.parse_time('2026-01-01T00:00:00+00:00')


def test_inspect_counts_statements_and_errors_inside_each_alter(tmp_path):
    results = check_workload.inspect(make_sweep(tmp_path), 1)
    assert results[0] == ('add-index', 'inplace', 2, 1, 'OK')
    assert results[1] == ('add-index', 'copy', 0, 0, 'LOW')


def test_inspect_marks_runs_below_the_threshold(tmp_path):
    results = check_workload.inspect(make_sweep(tmp_path), 3)
    assert results[0][-1] == 'LOW'


def test_inspect_needs_alter_results(tmp_path):
    with pytest.raises(FileNotFoundError):
        check_workload.inspect(tmp_path, 1)


def test_main_reports_low_runs_with_exit_code_1(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['check_workload.py', str(make_sweep(tmp_path))])
    assert check_workload.main() == 1
    output = capsys.readouterr().out
    assert output.startswith('change,algorithm,during_alter,errors,check')
    assert '2 ALTERs checked; 1 below threshold 1' in output


def test_main_returns_0_when_every_run_has_enough_statements(tmp_path, monkeypatch, capsys):
    write_csv(tmp_path / 'alter_results.csv',
              ['change', 'requested_algorithm', 'workload_csv', 'started_at_utc', 'ended_at_utc'],
              [['add-index', 'inplace', 'workload_a.csv', '2026-01-01T00:00:10+00:00', '2026-01-01T00:00:20+00:00']])
    write_csv(tmp_path / 'workload_a.csv', ['timestamp_utc', 'status'], [['2026-01-01T00:00:12+00:00', 'success']])
    monkeypatch.setattr(sys, 'argv', ['check_workload.py', str(tmp_path)])
    assert check_workload.main() == 0
    assert '0 below threshold' in capsys.readouterr().out


def test_main_exits_with_2_when_the_sweep_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['check_workload.py', str(tmp_path / 'nothing')])
    with pytest.raises(SystemExit) as error:
        check_workload.main()
    assert error.value.code == 2
