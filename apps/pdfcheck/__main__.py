"""Allow running as: python -m apps.pdfcheck FILE.pdf TERM [--case]"""

import sys
from apps.pdfcheck.pdfcheck import main

sys.exit(main())
