pytest_plugins = ["pytester"]

# Prevent autoloading plugins so we control exactly what's loaded in
# subprocess tests. This avoids interference from pytest-django (which
# would try to configure settings from the parent's DJANGO_SETTINGS_MODULE).
DEFAULT_PYTEST_FLAGS = [
    "--override-ini=addopts=",
    "-p",
    "route_coverage",
]
