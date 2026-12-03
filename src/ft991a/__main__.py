"""``python -m ft991a``: the same command line as the ``ft991a`` script.

For systems where the script directory is not on ``PATH`` (often Windows).
"""

import sys

from ft991a.cli import main

sys.exit(main())
