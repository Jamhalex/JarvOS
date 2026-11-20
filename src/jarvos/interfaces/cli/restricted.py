"""Common refusal for command families awaiting verified operation adapters."""

import sys


def refuse_unsupported():
    print("Operation restricted. A verified production adapter is not available for this command.", file=sys.stderr)
    return 1
