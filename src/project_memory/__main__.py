"""Entry point: python -m project_memory"""

import logging
import sys

from project_memory.server import create_server


def main() -> None:
    # stdout belongs to the MCP protocol, so every log line goes to stderr.
    logging.basicConfig(
        stream=sys.stderr,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    create_server().run()  # talks to the client over standard input/output


if __name__ == "__main__":
    main()