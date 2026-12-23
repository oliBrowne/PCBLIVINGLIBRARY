import sys

if not __package__:                 # started as `python <this folder>` (userconfig.self_command on Python 3.10): Python put
    import os                       # this folder on its path, where rules.py, app.py ... would be modules of their own
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p) != here]
    if os.path.dirname(here) not in sys.path:       # a source checkout; an installed ecadlib's folder is there already
        sys.path.insert(0, os.path.dirname(here))

from ecadlib.cli import main

sys.exit(main())
