import sys
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src.config import settings


def main():
    if not settings.deepseek_api_key:
        print("DeepSeek: NOT CONFIGURED")
        return 1

    url = f"{settings.deepseek_base_url.rstrip('/')}/models"

    request = Request(
        url,
        headers={
            "Authorization": f"Bearer {settings.deepseek_api_key}",
            "Accept": "application/json",
        },
        method="GET",
    )

    try:
        with urlopen(request, timeout=15) as response:
            print(f"DeepSeek: AVAILABLE (HTTP {response.status})")
            return 0

    except HTTPError as error:
        print(f"DeepSeek: HTTP ERROR {error.code}")
        return 1

    except (URLError, TimeoutError) as error:
        print(f"DeepSeek: CONNECTION ERROR ({error})")
        return 1


if __name__ == "__main__":
    sys.exit(main())
