
import logging
import os

# Create logs folder
os.makedirs("logs", exist_ok=True)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    handlers=[
        logging.FileHandler("logs/ree.log", encoding="utf-8"),
        logging.StreamHandler()
    ]
)


def get_logger(name):
    return logging.getLogger(name)
