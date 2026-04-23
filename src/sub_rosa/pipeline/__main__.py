"""Enable `python -m sub_rosa.pipeline <pdf>`."""
import sys

from sub_rosa.pipeline.cli import main

if __name__ == "__main__":
    sys.exit(main())
