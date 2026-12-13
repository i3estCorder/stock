import subprocess
import unittest
from pathlib import Path


class InteractiveTests(unittest.TestCase):
    def test_finder(self):
        subprocess.run(['node', 'tests/finder_ui.js'], cwd=Path(__file__).resolve().parents[1], check=True)
