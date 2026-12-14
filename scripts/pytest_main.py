"""`python -m pytest` for the runner, except that an exception escaping pytest (an unconfigure hook, say) exits 3.
Plain `python -m pytest` would exit 1, which the runner could not tell from a failed test."""
import os
import runpy
import sys
import traceback

sys.path[0] = os.getcwd()  # as `-m` would
try:
    runpy.run_module('pytest', run_name='__main__', alter_sys=True)
except SystemExit:
    raise
except BaseException:
    traceback.print_exc()
    sys.exit(3)
