# Cookbook: one command per ALTER

Each entry shows the command, the SQL it runs, what you should see, and what it means.

**Safety.** Run these only against a disposable lab database. Every example changes the schema, so reset before each one:

```bash
python reset_db.py --rows 1000000 --change add-index      # use --change add-fk for the two add-fk entries
python run_alter.py --change add-index --algorithm nocopy
```

`--dry-run` prints the SQL without running it. `python run_alter.py --list` shows all changes and algorithms. A smaller `--rows 1000` is fine for checking refusals and syntax, but the times will be much shorter.

**Where the numbers come from.** Medians of 5 runs from `results/final_20261124_195223`: MariaDB 11.4.13 in Docker, 1,000,000 rows, Windows 11 (Intel i7-13700H), with a concurrent write workload running. On another machine the times will differ; the pattern of which requests are accepted or refused should not.

**Reading the output.** A successful run prints `SUCCESS in 0.532s`. A refused run prints
`FAILURE in ...s - error 1846: ALGORITHM=... is not supported. Reason: ...`. Error 1846 means the server refused the algorithm you demanded instead of silently choosing a slower one. That is a result, not a bug.

DDL duration alone does not show whether writes were blocked. For that, compare the workload CSVs (see `docs/methodology.md`).

| `--algorithm` | Clause appended to the ALTER |
|---|---|
| `default` | none (server decides) |
| `blocking` | `ALGORITHM=COPY, LOCK=EXCLUSIVE` |
| `copy` | `ALGORITHM=COPY, LOCK=NONE` |
| `copy-shared` | `ALGORITHM=COPY, LOCK=SHARED` |
| `inplace` | `ALGORITHM=INPLACE, LOCK=NONE` |
| `nocopy` | `ALGORITHM=NOCOPY, LOCK=NONE` |
| `instant` | `ALGORITHM=INSTANT` |

---

## 1. Widen a column, cheap case (`widen-column-60`)

SQL: `ALTER TABLE user_table MODIFY COLUMN email_address VARCHAR(60) NOT NULL, <clause>;`

```bash
python run_alter.py --change widen-column-60 --algorithm instant
# expected: SUCCESS in 0.041s
```

| `--algorithm` | Result (median of 5) |
|---|---|
| default | SUCCESS, 0.015 s |
| instant | SUCCESS, 0.041 s |
| inplace | SUCCESS, 0.019 s |
| nocopy | SUCCESS, 0.017 s |
| copy | SUCCESS, 1.651 s |
| copy-shared | SUCCESS, 1.709 s |
| blocking | SUCCESS, 1.717 s |

**Meaning:** the old maximum (30 characters, 120 bytes) is below 128 bytes, so no stored value needs a longer length prefix and the change is metadata only. The first four rows are all tens of milliseconds, so differences between them are noise. Forcing a table copy is about 40 to 100 times slower.

## 2. Widen a column past 255 bytes (`widen-column-100`)

SQL: `ALTER TABLE user_table MODIFY COLUMN email_address VARCHAR(100) NOT NULL, <clause>;`

```bash
python run_alter.py --change widen-column-100 --algorithm instant
# expected: SUCCESS in 0.037s
```

| `--algorithm` | Result (median of 5) |
|---|---|
| default | SUCCESS, 0.025 s |
| instant | SUCCESS, 0.037 s |
| inplace | SUCCESS, 0.034 s |
| nocopy | SUCCESS, 0.033 s |
| copy | SUCCESS, 2.443 s |
| copy-shared | SUCCESS, 2.554 s |
| blocking | SUCCESS, 2.922 s |

**Meaning:** crossing 255 bytes does not force a rebuild here either, because the old maximum was still below 128 bytes. The rule is about the old maximum, not the new one.

## 3. Widen a column that needs a rebuild (`widen-column-rebuild`)

SQL: `ALTER TABLE user_table MODIFY COLUMN first_name VARCHAR(100) NOT NULL, <clause>;`

```bash
python run_alter.py --change widen-column-rebuild --algorithm instant
# expected: FAILURE in ...s - error 1846: ALGORITHM=INSTANT is not supported. Reason: Cannot change column type...
```

| `--algorithm` | Result (median of 5) |
|---|---|
| instant, nocopy, inplace | refused (error 1846, "Cannot change column type") |
| default | SUCCESS, 3.813 s |
| copy | SUCCESS, 3.654 s |
| copy-shared | SUCCESS, 2.641 s |
| blocking | SUCCESS, 3.831 s |

**Meaning:** the old maximum is 200 bytes (between 128 and 255) and the new one is 400, so longer values would need a 2-byte length prefix and the table must be rebuilt. Only the table-copy algorithms work. These runs vary a lot (the README reports a standard deviation of 0.7 s for `copy`), so do not read a ranking into the order of the copy variants.

## 4. Add an index (`add-index`)

SQL: `ALTER TABLE user_table ADD INDEX idx_username (username), <clause>;`

```bash
python run_alter.py --change add-index --algorithm nocopy
# expected: SUCCESS in 0.532s
```

| `--algorithm` | Result (median of 5) |
|---|---|
| nocopy | SUCCESS, 0.532 s |
| inplace | SUCCESS, 0.543 s |
| default | SUCCESS, 0.549 s |
| blocking | SUCCESS, 2.224 s |
| copy-shared | SUCCESS, 2.239 s |
| copy | SUCCESS, 2.268 s |
| instant | refused (error 1846, "ADD INDEX. Try ALGORITHM=NOCOPY") |

**Meaning:** an index can be built without rebuilding the table, so NOCOPY and INPLACE finish in about half a second while writes continue. Forcing a table copy takes about four times as long. INSTANT cannot add an index.

## 5. Change a column type (`change-type`)

SQL: `ALTER TABLE user_table MODIFY COLUMN birth_date DATETIME NOT NULL, <clause>;`

```bash
python run_alter.py --change change-type --algorithm copy
# expected: SUCCESS in 1.599s
```

| `--algorithm` | Result (median of 5) |
|---|---|
| instant, nocopy, inplace | refused (error 1846, "Cannot change column type") |
| copy | SUCCESS, 1.599 s |
| copy-shared | SUCCESS, 1.670 s |
| blocking | SUCCESS, 1.686 s |
| default | SUCCESS, 1.731 s |

**Meaning:** DATE to DATETIME changes the stored format, so a copy is unavoidable. On 11.4, `ALGORITHM=COPY, LOCK=NONE` lets writes continue during the copy. On 10.11 the same clause is refused. The first copy run in the sweep took 6.858 s, probably a cold cache, which is why the table uses medians.

## 6. Add a foreign key, checks ON (`add-fk`)

Run `python reset_db.py --rows 1000000 --change add-fk` first, because this change targets `orders`.

SQL: `ALTER TABLE orders ADD CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES user_table (id), <clause>;`

```bash
python run_alter.py --change add-fk --algorithm copy
# expected: SUCCESS in 6.012s
```

| `--algorithm` | Result (median of 5) |
|---|---|
| inplace, nocopy, instant | refused (error 1846, "Adding foreign keys needs foreign_key_checks=OFF") |
| copy | SUCCESS, 6.012 s |
| copy-shared | SUCCESS, 6.055 s |
| blocking | SUCCESS, 8.751 s |
| default | SUCCESS, 9.017 s |

**Meaning:** with `foreign_key_checks=ON` (the default), MariaDB validates every existing row, which forces a table copy. This is the slowest change in the lab.

## 7. Add a foreign key, checks OFF (`add-fk-fkchecks-off`)

Run `python reset_db.py --rows 1000000 --change add-fk` first.

SQL:
```sql
SET SESSION foreign_key_checks=0;
ALTER TABLE orders ADD CONSTRAINT fk_orders_user FOREIGN KEY (user_id) REFERENCES user_table (id), <clause>;
```

```bash
python run_alter.py --change add-fk-fkchecks-off --algorithm inplace
# expected: SUCCESS in 1.350s
```

| `--algorithm` | Result (median of 5) |
|---|---|
| default | SUCCESS, 0.813 s |
| nocopy | SUCCESS, 1.255 s |
| inplace | SUCCESS, 1.350 s |
| copy | SUCCESS, 3.626 s |
| blocking | SUCCESS, 3.913 s |
| copy-shared | SUCCESS, 4.029 s |
| instant | refused (error 1846, "ADD INDEX. Try ALGORITHM=NOCOPY") |

**Meaning:** with checks off, MariaDB does not validate existing rows, so the constraint is added without a copy. **Only do this after you have checked that there are no orphan rows**, because the constraint is accepted even when orphans exist:

```sql
SELECT COUNT(*) FROM orders o LEFT JOIN user_table u ON u.id = o.user_id WHERE u.id IS NULL;
```

The count must be 0. INSTANT is always refused because the foreign key needs an index on `user_id`.


---

## 8. A concurrent duplicate breaks a UNIQUE index (error 1062)

Sections 8 and 9 use a separate dataset, `results/advanced_extra/advanced.csv`: medians of 3 runs on MariaDB 11.4.13 with 1,000,000 rows. They use their own table, `lab_online`, so no `reset_db.py` step is needed. One command runs these cases and all the other advanced probes. It drops and recreates its `lab_*` tables, so use only the disposable lab database.

```bash
python advanced_experiments.py --out /tmp/advanced_check.csv --online-rows 1000000
# expected lines include: unique_dup_inplace_r1: error_code=1062 in ...s
```

SQL: `ALTER TABLE lab_online ADD UNIQUE INDEX uq_v (v), <clause>;` while a writer inserts the existing value `v1`.

| Clause | Result (median of 3) |
|---|---|
| `ALGORITHM=INPLACE, LOCK=NONE` | FAILURE, 0.42 s, error 1062 `Duplicate entry 'v1' for key 'uq_v'` |
| `ALGORITHM=COPY, LOCK=NONE` | FAILURE, 1.06 s, error 1062 |

**Meaning:** the writer's inserts succeed (no writer errors), and the ALTER fails because of the duplicates. The index is not created, while the inserted rows remain. Check for duplicates first, and stop conflicting writes until the index exists.

## 9. A concurrent long value breaks a narrowing change (error 1265)

Run the command in section 8.

SQL: `ALTER TABLE lab_online MODIFY v VARCHAR(10) NOT NULL, ALGORITHM=COPY, LOCK=NONE;` while a writer inserts 25-character values.

```text
expected lines include: narrow_long_copy_r1: error_code=1265 in ...s
```

| Clause | Result (median of 3) |
|---|---|
| `ALGORITHM=COPY, LOCK=NONE` | FAILURE, 0.66 s, error 1265 `Data truncated for column 'v' at row 1000001` |

**Meaning:** the seeded values fit in 10 characters, but a row inserted during the ALTER does not. The column stays `VARCHAR(30)` and the writer logs no errors. Check existing values and make sure the application has stopped writing long values before narrowing a column.
