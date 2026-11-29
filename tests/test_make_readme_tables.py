"""Unit tests for make_readme_tables.py: tables are built from a small synthetic sweep."""
import pandas as pd

import make_readme_tables as tables


def alter_row(run_id, change, algorithm, status, seconds):
    return dict(run_id=run_id, change=change, requested_algorithm=algorithm, status=status,
                duration_seconds=seconds, server_version='11.4.13-MariaDB', dataset_rows=1000000)


def workload_row(run_id, change, algorithm, max_ms, count, errors):
    return dict(run_id=run_id, change=change, algorithm=algorithm, phase='during', alter_status='success',
                max_ms=max_ms, count=count, errors=errors)


def make_sweep(tmp_path):
    alter = pd.DataFrame([
        alter_row('r1', 'add-index', 'instant', 'error', 0.0),      # refused
        alter_row('r2', 'add-index', 'nocopy', 'success', 0.5),
        alter_row('r3', 'add-index', 'copy', 'success', 2.0),
        alter_row('r4', 'add-index', 'blocking', 'success', 2.0),
        alter_row('r5', 'change-type', 'instant', 'error', 0.0),
        alter_row('r6', 'change-type', 'copy', 'success', 3.0),
        alter_row('r7', 'change-type', 'blocking', 'success', 3.0),
        alter_row('r8', 'widen-column-60', 'instant', 'error', 0.0),  # nothing online accepted
        alter_row('r9', 'widen-column-60', 'blocking', 'success', 1.0),
    ])
    workload = pd.DataFrame([
        workload_row('r2', 'add-index', 'nocopy', 12, 40, 0),
        workload_row('r3', 'add-index', 'copy', 20, 100, 0),
        workload_row('r4', 'add-index', 'blocking', 3000, 5, 2),
        workload_row('r6', 'change-type', 'copy', 15, 80, 0),
        workload_row('r7', 'change-type', 'blocking', 4000, 3, 1),
    ])
    (tmp_path / 'analysis').mkdir()
    alter.to_csv(tmp_path / 'alter_results.csv', index=False)
    workload.to_csv(tmp_path / 'analysis' / 'workload_by_phase.csv', index=False)
    return tmp_path


def line_starting_with(output, prefix):
    return next(line for line in output.splitlines() if line.startswith(prefix))


def test_tables_mark_refused_requests(tmp_path, capsys):
    tables.main(make_sweep(tmp_path))
    output = capsys.readouterr().out
    duration_table = output.split('**Worst write latency')[0]
    assert 'refused' in line_starting_with(duration_table, '| add-index')    # INSTANT was refused
    assert 'MariaDB 11.4.13-MariaDB, 1,000,000 rows' in output


def test_latency_table_shows_blocking_waits_and_statement_counts(tmp_path, capsys):
    tables.main(make_sweep(tmp_path))
    output = capsys.readouterr().out
    assert '3000 (5)' in output     # blocking COPY: worst wait and overlapping statements
    assert '12 (40)' in output      # NOCOPY


def test_friday_table_picks_the_cheapest_accepted_online_algorithm(tmp_path, capsys):
    tables.main(make_sweep(tmp_path))
    output = capsys.readouterr().out
    friday = output.split('**Friday table draft**')[1]
    add_index = line_starting_with(friday.lstrip(), '| add-index')
    assert 'ALGORITHM=NOCOPY' in add_index          # INSTANT was refused, NOCOPY is next
    assert '✅ yes' in add_index
    assert 'ALGORITHM=COPY, LOCK=NONE' in line_starting_with(friday.lstrip(), '| change-type')


def test_friday_table_flags_changes_without_an_online_algorithm(tmp_path, capsys):
    tables.main(make_sweep(tmp_path))
    friday = capsys.readouterr().out.split('**Friday table draft**')[1]
    assert 'plan a maintenance window' in line_starting_with(friday.lstrip(), '| widen-column-60')


def test_headline_figure_is_written(tmp_path, capsys):
    tables.headline_figure(make_sweep(tmp_path))
    assert (tmp_path / 'analysis' / 'fig_copy_vs_blocking.png').stat().st_size > 0
    assert 'figure written' in capsys.readouterr().out
