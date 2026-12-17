"""Entry point of the packaged app and of source runs; the code lives in `loro_api.cli`."""

import sys

from loro_api.cli import main

if __name__ == "__main__":
    sys.exit(main())
