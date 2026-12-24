"""`python -m tests.fake_google [--host HOST] [--port PORT]`: serve the fake Google (`tests.fake_google.server`)."""

import argparse

import uvicorn

from tests.fake_google.server import create_app

parser = argparse.ArgumentParser(description="Serve a fake Google, for the end-to-end tests.")
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8090)
args = parser.parse_args()
uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")
