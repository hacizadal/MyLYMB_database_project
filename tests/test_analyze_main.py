"""End-to-end test of analyze_results.py on a small synthetic sweep: no running MariaDB server required."""
import sys

import numpy as np
import pandas as pd

import analyze_results as analysis

ALTER_START = '2026-01-01T00:00:10+00:00'
ALTER_END = '2026-01-01T00:00:20+00:00'


def alter_row(run_id, algorithm, status, seconds, errno='', workload_csv=''):
    return dict(run_id=run_id, change='add-index', requested_algorithm=algorithm, status=status,
                duration_seconds=seconds, error='' if status == 'success' else 'refused', errno=errno,
                started_at_utc=ALTER_START, ended_at_utc=ALTER_END, workload_csv=workload_csv,
                server_version='11.4.13-MariaDB', dataset_rows=1000)


def workload_csv(path):
    rows = []
    for second in (2, 4, 12, 14, 25, 27):    # 2 baseline, 2 during, 2 after the ALTER
        rows.append(dict(timestamp_utc=f'2026-01-01T00:00:{second:02d}+00:00', thread=0, operation='INSERT',
                         latency_ms=1.5 if second < 10 else 40.0, status='success', errno='', error='',
                         rows_affected=1))
    pd.DataFrame(rows).to_csv(path, index=False)


def make_sweep(tmp_path):
    workload_csv(tmp_path / 'workload_ok.csv')
    alter = pd.DataFrame([
        alter_row('r1', 'inplace', 'success', 1.0, workload_csv=str(tmp_path / 'workload_ok.csv')),
        alter_row('r2', 'inplace', 'success', 3.0),
        alter_row('r3', 'instant', 'error', 0.0, errno=1846),
    ])
    alter.to_csv(tmp_path / 'alter_results.csv', index=False)
    return tmp_path


def test_alter_summary_counts_runs_and_statistics():
    alter = pd.DataFrame([alter_row('r1', 'inplace', 'success', 1.0),
                          alter_row('r2', 'inplace', 'success', 3.0),
                          alter_row('r3', 'instant', 'error', 0.0, errno=1846)])
    summary = analysis.alter_summary(alter).set_index('algorithm')
    assert summary.loc['inplace', 'runs'] == 2
    assert summary.loc['inplace', 'successes'] == 2
    assert summary.loc['inplace', 'median_s'] == 2.0
    assert summary.loc['inplace', 'stddev_s'] > 0
    assert summary.loc['instant', 'failures'] == 1
    assert np.isnan(summary.loc['instant', 'median_s'])


def test_classify_splits_statements_into_phases():
    workload = pd.DataFrame(dict(timestamp_utc=['2026-01-01T00:00:02+00:00', '2026-01-01T00:00:12+00:00',
                                                '2026-01-01T00:00:25+00:00'],
                                 latency_ms=[1.0, 1.0, 1.0]))
    phases = analysis.classify(workload, pd.Timestamp(ALTER_START), pd.Timestamp(ALTER_END))
    assert list(phases) == ['baseline', 'during', 'after']


def test_md_table_handles_empty_and_filled_frames():
    assert analysis.md_table(pd.DataFrame()) == '_no data_\n'
    table = analysis.md_table(pd.DataFrame([dict(a=1.23456, b='x')]))
    assert '| 1.235 | x |' in table


def test_main_writes_every_output(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(sys, 'argv', ['analyze_results.py', str(make_sweep(tmp_path))])
    assert analysis.main() == 0
    out = tmp_path / 'analysis'
    for name in ('alter_summary.csv', 'classified_alter_results.csv', 'workload_by_phase.csv', 'summary.md',
                 'fig_alter_duration.png', 'fig_workload_p95.png', 'fig_latency_distribution.png'):
        assert (out / name).stat().st_size > 0, name
    classified = pd.read_csv(out / 'classified_alter_results.csv')
    outcomes = dict(zip(classified.run_id, classified.outcome))
    assert outcomes['r3'] == 'expected_rejection'     # add-index + instant is a known error 1846
    assert outcomes['r1'] == 'success'
    assert 'analysis written to' in capsys.readouterr().out


def test_main_reports_a_missing_or_empty_sweep(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, 'argv', ['analyze_results.py', str(tmp_path)])
    assert analysis.main() == 2
    pd.DataFrame(columns=['run_id']).to_csv(tmp_path / 'alter_results.csv', index=False)
    assert analysis.main() == 2
