"""Allow running via 'python3 -m shorts_studio_mcp'."""

import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main())
