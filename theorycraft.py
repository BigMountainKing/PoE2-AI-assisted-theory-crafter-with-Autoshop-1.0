"""PoE2 AI assisted theory crafter with Autoshop 1.0"""

import argparse
import sys
from xml.etree.ElementTree import ParseError

import builds
import database
import engine
import experiments
import assistant_cli
import reports
import planner
from arena import pob_trade, sync


def main():
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for module in (builds, database, engine, experiments, assistant_cli, sync, pob_trade, reports, planner):
        module.register(commands)
    args = parser.parse_args()
    try:
        return args.run(args)
    except (OSError, ValueError, RuntimeError, ParseError) as error:
        parser.exit(1, f"Error: {error}\n")


if __name__ == "__main__":
    sys.exit(main())
