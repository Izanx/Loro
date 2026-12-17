"""`python -m loro_api`: the way an installed (pip) Loro starts, from login entries and from engines."""

import sys

from .cli import main

sys.exit(main())
