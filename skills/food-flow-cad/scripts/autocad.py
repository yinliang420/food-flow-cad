"""Generate an AutoCAD-hosted native DWG/PDF build script.

The normal food-flow generator creates ``overlay.dwg`` beside an immutable
``base.dwg``.  This module deliberately does not parse or write DWG files.
Instead it emits a small AutoLISP program and an AutoCAD script.  After the
operator opens ``base.dwg`` in full AutoCAD, the script inserts the R2018 DWG
with AutoCAD's own ``-INSERT`` command, explodes that block, sends every
``FF_ZONE_*`` layer to the back of the draw order, saves a new ``native.dwg``
and plots an A1 landscape window to ``native.pdf``.

This is a host-side artifact generator.  It cannot prove that AutoCAD is
installed or execute AutoLISP on the current machine.  The generated files
are intentionally conservative and refuse to overwrite either native output.
"""

from __future__ import annotations

from math import isfinite
from pathlib import Path
from typing import Any

__all__ = ["write_host"]


_LISP_FILENAME = "native_autocad.lsp"
_SCRIPT_FILENAME = "native_autocad.scr"
_BASE_FILENAME = "base.dwg"
_OVERLAY_FILENAME = "overlay.dwg"
_NATIVE_DWG_FILENAME = "native.dwg"
_NATIVE_PDF_FILENAME = "native.pdf"


def _absolute_file(folder: Path, name: str) -> Path:
    """Return an existing file under *folder* as a normalized absolute path."""

    path = (folder / name).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"required host input is missing: {path}")
    return path


def _number(value: float) -> str:
    """Format a WCS coordinate without locale-dependent punctuation."""

    rendered = f"{value:.12f}".rstrip("0").rstrip(".")
    return "0" if rendered in {"", "-0"} else rendered


def _point(value_x: float, value_y: float) -> str:
    return f"{_number(value_x)},{_number(value_y)}"


def _normalise_window(window: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    if not isinstance(window, tuple) or len(window) != 4:
        raise ValueError("window must be a four-value tuple (x1, y1, x2, y2)")
    values: list[float] = []
    for value in window:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise TypeError("window coordinates must be finite numbers")
        number = float(value)
        if not isfinite(number):
            raise ValueError("window coordinates must be finite numbers")
        values.append(number)
    x1, y1, x2, y2 = values
    left, right = sorted((x1, x2))
    bottom, top = sorted((y1, y2))
    if left == right or bottom == top:
        raise ValueError("window must have positive width and height")
    return left, bottom, right, top


def _autolisp_source(*, window: tuple[float, float, float, float]) -> str:
    """Build the AutoLISP source used by the generated ``.scr`` file."""

    x1, y1, x2, y2 = window
    window_ll = _point(x1, y1)
    window_ur = _point(x2, y2)

    # Keep this source limited to core AutoLISP and command-s.  In particular,
    # it must work on AutoCAD for Mac, where ActiveX/VLAX is unavailable.
    return f''';;; food-flow-cad native host runner
;;; Requires full AutoCAD for Mac or Windows.  AutoCAD LT for Mac is not a target.
;;; Open base.dwg before running native_autocad.scr.  Package files are
;;; resolved from DWGPREFIX, so the folder can be moved without regeneration.
(setq FF_HOST_WINDOW_LL "{window_ll}")
(setq FF_HOST_WINDOW_UR "{window_ur}")

(defun FF_HOST_MESSAGE (message)
  (princ (strcat "\\n[food-flow-cad] " message))
)

(defun FF_HOST_EXISTS_P (path / handle)
  (if (setq handle (open path "r"))
    (progn (close handle) T)
    nil
  )
)

(defun FF_HOST_CURRENT_DWG ()
  (strcat (getvar "DWGPREFIX") (getvar "DWGNAME"))
)

(defun FF_HOST_ZONE_LAYER_P (layer)
  (and layer (wcmatch (strcase layer) "FF_ZONE_*"))
)

(defun FF_HOST_ZONE_SET (/ all result index entity data layer)
  (if (setq all (ssget "_X"))
    (progn
      (setq result (ssadd) index 0)
      (while (< index (sslength all))
        (setq entity (ssname all index))
        (setq data (entget entity))
        (setq layer (cdr (assoc 8 data)))
        (if (FF_HOST_ZONE_LAYER_P layer)
          (ssadd entity result)
        )
        (setq index (1+ index))
      )
      (if (> (sslength result) 0) result nil)
    )
  )
)

(defun FF_HOST_SEND_ZONES_BACK (/ zones)
  (if (setq zones (FF_HOST_ZONE_SET))
    (command-s "_.DRAWORDER" zones "" "_Back")
  )
)

(defun c:FF_HOST_BUILD (/ old-error *error* undo-open old-filedia native-current before-insert old-background)
  (setq old-error *error*)
  (setq undo-open nil)
  (setq old-filedia nil)
  (setq native-current nil)
  (setq *error*
    (lambda (message)
      ;; End the insert group and restore FILEDIA whenever a host command
      ;; fails.  Never issue UNDO Back here: it could jump to an unrelated
      ;; user mark.  If the destination drawing has already been made current,
      ;; close it without saving; base.dwg itself is never saved.
      (if undo-open
        (progn
          (setq undo-open nil)
          (command-s "_.UNDO" "_End")
        )
      )
      (if old-filedia (setvar "FILEDIA" old-filedia))
      (if old-background (setvar "BACKGROUNDPLOT" old-background))
      (setq *error* old-error)
      (if native-current (command-s "_.CLOSE" "_No"))
      (FF_HOST_MESSAGE (strcat "aborted: " message))
      (princ)
    )
  )
  ;; Resolve all package files from the active drawing directory at execution
  ;; time.  This works on Windows (backslashes) and macOS paths alike.
  (setq FF_HOST_ROOT (getvar "DWGPREFIX"))
  (setq FF_HOST_BASE (strcat FF_HOST_ROOT "base.dwg"))
  (setq FF_HOST_OVERLAY (strcat FF_HOST_ROOT "overlay.dwg"))
  (setq FF_HOST_NATIVE_DWG (strcat FF_HOST_ROOT "native.dwg"))
  (setq FF_HOST_NATIVE_PDF (strcat FF_HOST_ROOT "native.pdf"))
  (cond
    ((/= (strcase (FF_HOST_CURRENT_DWG)) (strcase FF_HOST_BASE))
      (FF_HOST_MESSAGE "open the supplied base.dwg before running native_autocad.scr")
    )
    ((not (FF_HOST_EXISTS_P FF_HOST_OVERLAY))
      (FF_HOST_MESSAGE "overlay.dwg was not found")
    )
    ((FF_HOST_EXISTS_P FF_HOST_NATIVE_DWG)
      (FF_HOST_MESSAGE "refusing to overwrite existing native.dwg")
    )
    ((FF_HOST_EXISTS_P FF_HOST_NATIVE_PDF)
      (FF_HOST_MESSAGE "refusing to overwrite existing native.pdf")
    )
    (T
      ;; First make a copy and switch the active document to native.dwg.
      ;; This guarantees that an INSERT/PLOT failure cannot dirty the
      ;; immutable base.dwg.  FILEDIA=0 exposes SAVEAS's command prompts.
      (setq old-filedia (getvar "FILEDIA"))
      (setq old-background (getvar "BACKGROUNDPLOT"))
      (setvar "BACKGROUNDPLOT" 0)
      (setvar "FILEDIA" 0)
      (command-s "_.SAVEAS" "" FF_HOST_NATIVE_DWG)
      (setvar "FILEDIA" old-filedia)
      (if (/= (strcase (FF_HOST_CURRENT_DWG)) (strcase FF_HOST_NATIVE_DWG))
        (progn (FF_HOST_MESSAGE "SAVEAS failed") (exit))
      )
      (setq native-current T)
      (setvar "TILEMODE" 1)
      (command-s "_.UCS" "_World")
      (command-s "_.PLAN" "_World")

      (command-s "_.UNDO" "_Begin")
      (setq undo-open T)

      ;; The DWG is inserted and exploded by AutoCAD itself.  Supplying both
      ;; X and Y scales keeps the sequence valid for external drawing insertion.
      (setq before-insert (entlast))
      (command-s "_.-INSERT" FF_HOST_OVERLAY "_non" "0,0,0" "1" "1" "0")
      (if (or (eq before-insert (entlast))
              (/= "INSERT" (cdr (assoc 0 (entget (entlast))))))
        (progn (FF_HOST_MESSAGE "INSERT failed") (exit))
      )
      (command-s "_.EXPLODE" "_L" "")
      (FF_HOST_SEND_ZONES_BACK)
      (command-s "_.ZOOM" "_Window" FF_HOST_WINDOW_LL FF_HOST_WINDOW_UR)

      ;; Detailed -PLOT configuration is used so the window, A1 paper and
      ;; landscape orientation do not depend on the current page setup.
      (command-s "_.-PLOT"
        "_Y" ""
        "AutoCAD PDF (High Quality Print).pc3"
        "ISO A1 (841.00 x 594.00 MM)"
        "_Millimeters" "_Landscape" "_N"
        "_Window" FF_HOST_WINDOW_LL FF_HOST_WINDOW_UR
        "_Fit" "_Center" "_N"
        "_Y" "_Wireframe" "_Y" FF_HOST_NATIVE_PDF "_N" "_Y"
      )

      ;; Persist the active native drawing only after plotting succeeds.
      (setvar "BACKGROUNDPLOT" old-background)
      (if (not (FF_HOST_EXISTS_P FF_HOST_NATIVE_PDF))
        (progn (FF_HOST_MESSAGE "PLOT failed") (exit))
      )
      (command-s "_.QSAVE")
      (command-s "_.UNDO" "_End")
      (setq undo-open nil)
      (setq *error* old-error)
      (FF_HOST_MESSAGE "created native.dwg and native.pdf")
    )
  )
  (princ)
)

(princ)
'''


def _script_source() -> str:
    # Resolve the LISP beside the active drawing so the folder can be moved and
    # Windows backslashes never need to be embedded in a generated string.  The
    # final command is intentionally left open so AutoCAD does not close a
    # user's session after the native outputs are created.
    return '(load (strcat (getvar "DWGPREFIX") "native_autocad.lsp"))\nFF_HOST_BUILD\n'


def _write_text(path: Path, content: str) -> None:
    # pathlib.Path.write_text gained the newline argument only after the
    # Python 3.9 runtime still used by some AutoCAD workstations.
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def write_host(folder: Path, window: tuple[float, float, float, float]) -> dict[str, Any]:
    """Emit the native AutoCAD host artifacts for one generated scenario.

    Parameters
    ----------
    folder:
        Output directory containing the immutable ``base.dwg`` copy and the
        generated R2018 ``overlay.dwg``.  The directory itself is not created
        implicitly, so a caller cannot accidentally target a misspelled path.
    window:
        Four WCS millimetre coordinates ``(x1, y1, x2, y2)``.  The two corners
        are normalized to lower-left/upper-right for ``-PLOT``.

    Returns
    -------
    dict
        Paths under the keys ``lisp``, ``scr``, ``base``, ``overlay``,
        ``native_dwg``, ``native_pdf`` and the normalized ``window`` tuple.

    Raises
    ------
    FileExistsError
        If a native output already exists.  This avoids overwriting a prior
        host result and, in particular, never overwrites ``base.dwg``.
    FileNotFoundError, NotADirectoryError, TypeError, ValueError
        For invalid input paths or plotting windows.

    Notes
    -----
    The function only writes the two generated runner files.  It does not
    install AutoCAD, invoke a CAD host, modify ``base.dwg``, or claim native
    execution.  A licensed full AutoCAD host must run ``native_autocad.scr``
    after opening ``base.dwg``.  Secure Load may require the output directory
    to be a trusted path in that host profile.
    """

    root = Path(folder)
    if not root.exists():
        raise FileNotFoundError(f"host output directory is missing: {root}")
    if not root.is_dir():
        raise NotADirectoryError(f"host output path is not a directory: {root}")
    root = root.resolve()

    normalized_window = _normalise_window(window)
    base = _absolute_file(root, _BASE_FILENAME)
    overlay = _absolute_file(root, _OVERLAY_FILENAME)
    native_dwg = root / _NATIVE_DWG_FILENAME
    native_pdf = root / _NATIVE_PDF_FILENAME
    for output in (native_dwg, native_pdf):
        if output.exists():
            raise FileExistsError(f"refusing to overwrite native host output: {output}")

    lisp_path = root / _LISP_FILENAME
    script_path = root / _SCRIPT_FILENAME
    _write_text(
        lisp_path,
        _autolisp_source(window=normalized_window),
    )
    _write_text(script_path, _script_source())
    return {
        "lisp": lisp_path,
        "scr": script_path,
        "base": base,
        "overlay": overlay,
        "native_dwg": native_dwg,
        "native_pdf": native_pdf,
        "window": normalized_window,
    }
