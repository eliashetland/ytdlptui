"""The user's remembered choices, used as defaults next time."""

import json

from .config import CONFIG_DIR, SETTINGS_FILE


class Settings:
    def __init__(self):
        try:
            values = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            values = {}
        self.values = values if isinstance(values, dict) else {}

    def get(self, name, default=None):
        return self.values.get(name, default)

    def remember(self, **values):
        """Store something the user explicitly picked."""
        self.values.update(values)
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            SETTINGS_FILE.write_text(json.dumps(self.values, indent=2), encoding="utf-8")
        except OSError:
            pass  # Remembering choices is only a convenience.

    def forget(self):
        self.values.clear()
        SETTINGS_FILE.unlink(missing_ok=True)
