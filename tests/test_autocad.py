from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path


SCRIPT_DIR = Path(__file__).parents[1] / "skills" / "food-flow-cad" / "scripts"
MODULE_SPEC = importlib.util.spec_from_file_location("food_flow_cad_autocad", SCRIPT_DIR / "autocad.py")
assert MODULE_SPEC is not None and MODULE_SPEC.loader is not None
AUTOCAD = importlib.util.module_from_spec(MODULE_SPEC)
sys.modules[MODULE_SPEC.name] = AUTOCAD
MODULE_SPEC.loader.exec_module(AUTOCAD)


class WriteHostTests(unittest.TestCase):
    def make_inputs(self, root: Path) -> tuple[Path, bytes, int]:
        root.mkdir(parents=True, exist_ok=True)
        base_bytes = b"AC1032\x00base fixture\n"
        base = root / "base.dwg"
        base.write_bytes(base_bytes)
        overlay = root / "overlay.dwg"
        overlay.write_bytes(b"AC1032\x00overlay fixture\n")
        before_mtime = base.stat().st_mtime_ns
        return base, base_bytes, before_mtime

    def test_emits_host_runner_without_touching_base(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "食品 flow plan"
            base, original, before_mtime = self.make_inputs(root)
            artifacts = AUTOCAD.write_host(root, (12000, 40000, -1000, -2000))

            self.assertEqual(artifacts["window"], (-1000.0, -2000.0, 12000.0, 40000.0))
            self.assertEqual(base.read_bytes(), original)
            self.assertEqual(base.stat().st_mtime_ns, before_mtime)
            self.assertFalse((root / "native.dwg").exists())
            self.assertFalse((root / "native.pdf").exists())

            lisp = Path(artifacts["lisp"]).read_text(encoding="utf-8")
            script = Path(artifacts["scr"]).read_text(encoding="utf-8")
            self.assertIn("_.-INSERT", lisp)
            self.assertIn("_.EXPLODE", lisp)
            self.assertIn("FF_ZONE_*", lisp)
            self.assertIn("_.DRAWORDER", lisp)
            self.assertIn("_.-PLOT", lisp)
            self.assertIn("ISO A1 (841.00 x 594.00 MM)", lisp)
            self.assertIn('"_Landscape"', lisp)
            self.assertIn("_.SAVEAS", lisp)
            self.assertIn("native.dwg", lisp)
            self.assertIn("native.pdf", lisp)
            self.assertIn('(load (strcat (getvar "DWGPREFIX")', script)
            self.assertIn("FF_HOST_BUILD", script)
            self.assertNotIn(str(root), lisp)
            self.assertNotIn('"_.UNDO" "_Back"', lisp)

    def test_rejects_existing_native_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_inputs(root)
            (root / "native.dwg").write_bytes(b"keep")
            with self.assertRaises(FileExistsError):
                AUTOCAD.write_host(root, (0, 0, 10, 10))

    def test_rejects_invalid_inputs(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(FileNotFoundError):
                AUTOCAD.write_host(root, (0, 0, 10, 10))

            (root / "base.dwg").write_bytes(b"AC1032")
            with self.assertRaises(FileNotFoundError):
                AUTOCAD.write_host(root, (0, 0, 10, 10))

            (root / "overlay.dwg").write_bytes(b"AC1032")
            with self.assertRaises(ValueError):
                AUTOCAD.write_host(root, (0, 0, 0, 10))
            with self.assertRaises(ValueError):
                AUTOCAD.write_host(root, (0, 0, float("nan"), 10))
            with self.assertRaises(TypeError):
                AUTOCAD.write_host(root, (0, 0, "10", 10))


if __name__ == "__main__":
    unittest.main()
