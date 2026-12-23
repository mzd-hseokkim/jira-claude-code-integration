#!/usr/bin/env python3
"""context-update.py의 옛 이름. 이 이름으로 부르던 곳을 위해 남긴다."""

import os
import runpy

runpy.run_path(os.path.join(os.path.dirname(os.path.abspath(__file__)), "context-update.py"), run_name="__main__")
