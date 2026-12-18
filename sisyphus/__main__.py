"""Entry point for ``python -m sisyphus``.

The version check runs before anything else is imported, so a judge on an old Python
gets one clear sentence instead of a syntax error from deep inside the package.
"""

import sys

if sys.version_info < (3, 9):
    sys.stderr.write(
        "sisyphus needs Python 3.9 or later; this is Python %d.%d\n"
        % sys.version_info[:2]
    )
    sys.exit(2)

from sisyphus.cli import main  # noqa: E402  (must follow the version check)

sys.exit(main(sys.argv[1:]))
