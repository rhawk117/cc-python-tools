"""Run the package: serve the Python facts tools over stdio."""

from python_facts_mcp.server import server


def main() -> int:
    server.run()
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
