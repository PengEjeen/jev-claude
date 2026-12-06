"""The end-to-end selftest is part of the suite: `npm test` fails if the pipeline cannot run unattended."""
import subprocess
import sys
import unittest
from pathlib import Path

SELFTEST = Path(__file__).with_name('selftest.py')


class Selftest(unittest.TestCase):
    def test_pipeline_selftest_passes(self):
        result = subprocess.run([sys.executable, str(SELFTEST)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                universal_newlines=True, timeout=180)
        self.assertEqual(result.returncode, 0, result.stdout[-3000:])
        self.assertIn('SELFTEST PASS', result.stdout)


if __name__ == '__main__':
    unittest.main()
