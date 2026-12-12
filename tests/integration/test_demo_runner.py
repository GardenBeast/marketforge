import importlib.util
from pathlib import Path

_module_path = Path(__file__).parents[2] / "demo" / "run_demo.py"
_spec = importlib.util.spec_from_file_location("marketforge_demo_runner", _module_path)
assert _spec is not None and _spec.loader is not None
_demo = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_demo)
main = _demo.main


def test_dedicated_demo_runner_executes_and_reveals_a_change_on_second_scan(tmp_path, capsys):
    db = tmp_path / "demo.sqlite"
    assert main(["--db", str(db)]) == 0
    discovery = capsys.readouterr().out
    assert "SYNTHETIC DEMO" in discovery
    assert "candidate:demo-nordline" in discovery
    assert main(["--db", str(db)]) == 0
    baseline = capsys.readouterr().out
    assert "data_mode=synthetic" in baseline
    assert "Нет предыдущего снимка" in baseline
    assert main(["--db", str(db)]) == 0
    changed = capsys.readouterr().out
    assert "price изменился с 4490.0 до 3890.0" in changed
    assert "Внимание: это synthetic данные" in changed
