"""JarvOS module entry point for the JarvOS heartbeat CLI."""

from jarvos.interfaces.cli.heartbeat import main


if __name__ == "__main__":
    raise SystemExit(main())
