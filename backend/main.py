
from backend.core.config import settings


def start_application():

    print("=" * 45)
    print(f"Welcome to {settings.APP_NAME}")
    print(settings.APP_DESCRIPTION)
    print(f"Version: {settings.VERSION}")
    print(f"Environment: {settings.ENVIRONMENT}")
    print("=" * 45)


if __name__ == "__main__":
    start_application()
