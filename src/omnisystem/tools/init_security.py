"""Compatibility launcher for checkout security provisioning."""

from runpy import run_path

from jarvos.paths import repository_path


if __name__ == "__main__":
    run_path(repository_path("scripts/init_security.py"), run_name="__main__")
