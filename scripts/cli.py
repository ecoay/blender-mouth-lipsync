"""Parse args after Blender's `--` separator. Safe to import from headless scripts."""
import sys


def argv():
    if "--" in sys.argv:
        return sys.argv[sys.argv.index("--") + 1 :]
    return sys.argv[1:]


def parse(parser):
    return parser.parse_args(argv())
