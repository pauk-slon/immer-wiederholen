import logging

import uvicorn

from wiederholen.tracing import configure_tracing, instrument_redis
from wiederholen.whatsapp.app import create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    configure_tracing()
    instrument_redis()
    # The access log would show the verify token in the URL of the webhook check
    uvicorn.run(create_app(), host="0.0.0.0", port=8000, access_log=False)


if __name__ == "__main__":  # pragma: no cover
    main()
