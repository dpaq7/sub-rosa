"""Enable `python -m scrawlv2.pipeline <pdf>`."""
import sys

from scrawlv2.pipeline.cli import main

if __name__ == "__main__":
    sys.exit(main())
