"""Windows double-click launcher."""

from ctypes import windll
from app import launch

try:
    launch()
except (OSError, RuntimeError) as error:
    windll.user32.MessageBoxW(None, str(error), 'Add Fusion Project', 0x10)
