"""Inspect only the pending warehouse executable expression; no dbt invocation."""
import ast
from pathlib import Path
import types
import unittest


class LinuxRunnerTests(unittest.TestCase):
    def test_warehouse_selects_native_dbt_executable(self):
        root = Path(__file__).resolve().parents[2]
        source = (root / 'scripts/run_gold_warehouse.py').read_text(encoding='utf-8-sig')
        calls = [n for n in ast.walk(ast.parse(source))
                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == 'with_name']
        self.assertEqual(len(calls), 1)
        expr = compile(ast.Expression(calls[0].args[0]), '<synthetic-platform-case>', 'eval')
        self.assertEqual(eval(expr, {'os': types.SimpleNamespace(name='posix')}), 'dbt')
        self.assertEqual(eval(expr, {'os': types.SimpleNamespace(name='nt')}), 'dbt.exe')


if __name__ == '__main__':
    unittest.main()
