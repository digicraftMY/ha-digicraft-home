from datetime import timedelta
from typing import Final

DOMAIN: Final = "digicraft_home"
MANUFACTURER: Final = "Digicraft"

CONF_KEY: Final = "confirmation_key"
CONF_LEVEL: Final = "security_level"
CONF_TERMS: Final = "terms"
CONF_TERMS_ACCEPTED_AT: Final = "terms_accepted_at"
CONF_TERMS_VERSION: Final = "terms_version"
CONF_UNDERSTOOD: Final = "understood"

TERMS_URL: Final = "https://iothub-v2-local-api-docs.digicraft.app/terms-of-service"
TERMS_VERSION: Final = "2026-12-24"

SERVICE_TYPE: Final = "_digicraft._tcp.local."

PING_INTERVAL: Final = timedelta(seconds=30)
RETRY_INTERVAL: Final = timedelta(seconds=10)
RETRY_COUNT: Final = 3
FULL_CHECK_INTERVAL: Final = timedelta(minutes=5)
