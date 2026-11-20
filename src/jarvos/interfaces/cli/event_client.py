def main(argv=None):
    from jarvos.interfaces.cli.restricted import refuse_unsupported

    return refuse_unsupported()


if __name__ == "__main__":
    raise SystemExit(main())
