"""Entry point: python -m project_memory"""

from project_memory.server import create_server


def main() -> None:
    create_server().run()  # talks to the client over standard input/output


if __name__ == "__main__":
    main()