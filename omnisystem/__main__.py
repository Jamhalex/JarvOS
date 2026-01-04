"""OmniSystem module entrypoint for the JarvOS heartbeat CLI."""

from omnisystem.packages.jarvos.heartbeat_cli import main


if __name__ == "__main__":
    raise SystemExit(main())
