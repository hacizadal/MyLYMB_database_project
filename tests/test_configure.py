"""configure.py must create a random .env once and never overwrite an existing one."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_configure(folder):
    return subprocess.run([sys.executable, str(folder / 'configure.py')], capture_output=True, text=True,
                          check=True).stdout


def test_creates_a_random_password_once(tmp_path):
    shutil.copy(ROOT / 'configure.py', tmp_path / 'configure.py')
    assert 'Created local .env' in run_configure(tmp_path)
    password = (tmp_path / '.env').read_text().strip().split('=', 1)[1]
    assert len(password) == 48          # 24 random bytes as hex

    assert 'Keeping existing .env' in run_configure(tmp_path)
    assert (tmp_path / '.env').read_text().strip().split('=', 1)[1] == password
