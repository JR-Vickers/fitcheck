import logging
import os

from dotenv import load_dotenv

from src.bot import build_app
from src.db import init_db

load_dotenv()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)


def main():
    init_db()

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        logger.error("TELEGRAM_BOT_TOKEN not set in environment")
        raise SystemExit(1)

    logger.info("Starting Fitcheck bot...")
    app = build_app(token)
    app.run_polling()


if __name__ == "__main__":
    main()
