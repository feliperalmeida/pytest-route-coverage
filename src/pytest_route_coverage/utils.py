import os
import secrets
import socket

import pytest


def is_enabled(config: pytest.Config) -> bool:
    return config.getoption("--route-coverage", default=False)


def generate_parallel_suffix() -> str:
    """Generate a unique suffix for parallel coverage files.

    Format: {hostname}.{pid}.{random_6hex} (mirrors coverage.py).
    """
    return f"{socket.gethostname()}.{os.getpid()}.{secrets.token_hex(3)}"
