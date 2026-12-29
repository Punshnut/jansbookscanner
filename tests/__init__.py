"""Tests; run as `python -m tests.<name>` from the repository root."""
import os
import tempfile

os.environ.setdefault("JBS_HOME", tempfile.mkdtemp(prefix="jbs-test-"))          # a test that forgets to say where it works must never write between somebody's books
