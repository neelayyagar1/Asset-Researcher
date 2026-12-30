"""Settings every test starts from.

The site's bare address is a choice between two products. Almost every
test of `app.py` is a test of the Researcher and opens it the way they
always have, with no address at all, so the front door is pinned to the
Researcher here. The tests of the door itself (tests/test_front_door.py)
take the pin off.
"""

import os

os.environ.setdefault("FRONT_DOOR", "researcher")
