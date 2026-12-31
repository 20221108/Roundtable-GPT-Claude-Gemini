"""Run the hook with isolated imports, even if the working directory is untrusted."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import council

council.main()
