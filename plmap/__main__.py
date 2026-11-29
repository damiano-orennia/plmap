import logging
import os
import sys

from .cli import main

main()
# exit hard so a stalled background HTTP thread (Mapillary, behind some proxies) cannot block process exit
logging.shutdown(); sys.stdout.flush(); sys.stderr.flush()
os._exit(0)
