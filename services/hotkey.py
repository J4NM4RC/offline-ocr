"""System-wide hotkey using pynput (local keyboard hook, no network).

The listener runs in its own thread and emits a Qt signal, so slots run on the GUI thread.
If pynput is unavailable (or the OS forbids global hooks, e.g. Wayland) registration fails
gracefully and the app falls back to an in-window shortcut.
"""
from __future__ import annotations

import re

from PySide6.QtCore import QObject, Signal

_MODIFIERS = {"ctrl": "<ctrl>", "control": "<ctrl>", "shift": "<shift>", "alt": "<alt>",
              "meta": "<cmd>", "win": "<cmd>", "cmd": "<cmd>", "super": "<cmd>"}
_NAMED_KEYS = {"space": "<space>", "tab": "<tab>", "return": "<enter>", "enter": "<enter>",
               "esc": "<esc>", "escape": "<esc>", "backspace": "<backspace>", "del": "<delete>",
               "delete": "<delete>", "ins": "<insert>", "insert": "<insert>", "home": "<home>",
               "end": "<end>", "pgup": "<page_up>", "pgdown": "<page_down>", "up": "<up>",
               "down": "<down>", "left": "<left>", "right": "<right>", "print": "<print_screen>",
               "printscreen": "<print_screen>"}


def to_pynput(sequence: str) -> str:
    """Convert 'Ctrl+Shift+O' to pynput's '<ctrl>+<shift>+o'. Raises ValueError if unusable."""
    parts = [p.strip() for p in sequence.split("+") if p.strip()]
    if sequence.strip().endswith("++"):
        parts.append("+")
    if len(parts) < 2 and not (len(parts) == 1 and re.fullmatch(r"F([1-9]|1\d|2[0-4])", parts[0], re.I)):
        raise ValueError("A global shortcut needs at least one modifier key (Ctrl, Alt, Shift) plus a key.")
    mods: list[str] = []
    key = None
    for part in parts:
        low = part.lower()
        if low in _MODIFIERS:
            token = _MODIFIERS[low]
            if token not in mods:
                mods.append(token)
        else:
            if key is not None:
                raise ValueError("Only one non-modifier key is allowed.")
            if re.fullmatch(r"f([1-9]|1\d|2[0-4])", low):
                key = f"<{low}>"
            elif low in _NAMED_KEYS:
                key = _NAMED_KEYS[low]
            elif len(part) == 1:
                key = low
            else:
                raise ValueError(f"Unsupported key '{part}'.")
    if key is None:
        raise ValueError("The shortcut needs a non-modifier key.")
    if not mods and not key.startswith("<f"):
        raise ValueError("A global shortcut needs at least one modifier key.")
    return "+".join(mods + [key])


class GlobalHotkey(QObject):
    triggered = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._listener = None
        self.error = ""

    @property
    def active(self) -> bool:
        return self._listener is not None

    def register(self, sequence: str) -> bool:
        self.unregister()
        self.error = ""
        try:
            combo = to_pynput(sequence)
        except ValueError as exc:
            self.error = str(exc)
            return False
        try:
            from pynput import keyboard  # imported lazily: fails on headless / unsupported systems
            listener = keyboard.GlobalHotKeys({combo: self.triggered.emit})
            listener.daemon = True
            listener.start()
        except Exception as exc:
            self.error = f"Global shortcuts are not available on this system ({type(exc).__name__}). " \
                         "The shortcut will only work while the app window is focused."
            return False
        self._listener = listener
        return True

    def unregister(self) -> None:
        if self._listener is not None:
            try:
                self._listener.stop()
            except Exception:
                pass
            self._listener = None
