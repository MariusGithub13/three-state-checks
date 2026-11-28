"""Allow running as: python -m apps.linkcheck URLS.txt"""

import sys
from apps.linkcheck.linkcheck import main

sys.exit(main())
