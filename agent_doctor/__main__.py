"""Module execution entrypoint: python3 -m agent_doctor."""

import sys
from .cli import main

if __name__ == "__main__":
    sys.exit(main())
