# Lets `pytest path/to/tests` work from any folder without `pip install -e .`.
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
