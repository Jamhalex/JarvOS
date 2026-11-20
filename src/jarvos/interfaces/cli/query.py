import json


def main(argv=None):
    import getpass
    import sqlite3
    import sys

    from jarvos.application.local_reads import read_configuration
    from jarvos.application.local_settings import configure_setting
    from jarvos.infrastructure.storage.runtime_root import start_runtime
    from jarvos.interfaces.cli.restricted import refuse_unsupported

    arguments = list(sys.argv[1:] if argv is None else argv)
    show = arguments == ["mode", "show"]
    change = len(arguments) == 3 and arguments[:2] == ["mode", "set"]
    if not (show or change):
        return refuse_unsupported()
    try:
        if not sys.stdin.isatty() or not sys.stderr.isatty():
            raise PermissionError("Run from an interactive local terminal")
        start_runtime()
        token = getpass.getpass("Session token: ")
        if show:
            result = read_configuration(token, "mode")
        else:
            result = configure_setting(token, "mode", arguments[2], getpass.getpass("Confirmation challenge: "))
        print(json.dumps(result))
        return 0
    except (OSError, ValueError, RuntimeError, EOFError, sqlite3.Error):
        return refuse_unsupported()


if __name__ == "__main__":
    raise SystemExit(main())
