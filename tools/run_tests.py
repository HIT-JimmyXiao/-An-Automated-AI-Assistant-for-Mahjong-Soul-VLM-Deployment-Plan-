"""Run offline unittest cases from a source checkout, including child fixtures."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = str(ROOT / 'src')
TESTS = str(ROOT / 'tests')


def main():
    os.environ['PYTHONPATH'] = os.pathsep.join(filter(None, [SRC, os.environ.get('PYTHONPATH')]))
    sys.path[:0] = [SRC, TESTS]
    if len(sys.argv) > 1:
        suite = unittest.defaultTestLoader.loadTestsFromNames(sys.argv[1:])
    else:
        suite = unittest.defaultTestLoader.discover(TESTS, pattern='test_*.py')
        suite.addTests(unittest.defaultTestLoader.loadTestsFromName('selftest'))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    if len(sys.argv) == 1:
        import subprocess
        for name in ('test_table_window.py', 'test_retry_window.py'):
            subprocess.run([sys.executable, '-B', str(ROOT / 'tests' / name)], check=True, timeout=40)
    return 0


if __name__ == '__main__':
    sys.exit(main())
