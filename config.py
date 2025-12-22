import os
from dotenv import load_dotenv

load_dotenv()
# Define your environment variables in a .env file
# Username (same for all environments)
GEOCAT_USERNAME = os.getenv('GEOCAT_USERNAME')

# Environment-specific passwords
GEOCAT_PASSWORD_DEV = os.getenv('GEOCAT_PASSWORD_DEV')
GEOCAT_PASSWORD_PROD = os.getenv('GEOCAT_PASSWORD_PROD')

PROXY_HTTP = os.getenv('HTTP_PROXY')
PROXY_HTTPS = os.getenv('HTTPS_PROXY')

ENVIRONMENT = 'DEV'  # Default environment
API_URLS = {
    'PROD': 'https://geocat.ch/geonetwork/srv/api',
    'INT': 'https://geocat-int.dev.bgdi.ch/geonetwork/srv/api',
    'DEV': 'https://geocat-dev.dev.bgdi.ch/geonetwork/srv/api'
}
API_URL = API_URLS.get(ENVIRONMENT)

# Passwords dictionary for multi-environment support
PASSWORDS = {
    'PROD': GEOCAT_PASSWORD_PROD,
    'INT': GEOCAT_PASSWORD_DEV,  # Assuming INT uses same as DEV
    'DEV': GEOCAT_PASSWORD_DEV
}

# Select password based on environment (for backward compatibility)
GEOCAT_PASSWORD = PASSWORDS.get(ENVIRONMENT)

# Validate configuration
if not GEOCAT_PASSWORD:
    raise ValueError(f"No password configured for environment '{ENVIRONMENT}'")

PARAMETER_UUID_PROCESSING = 'OVERWRITE'
TRANSFORMATION_TO_ECH0271='schema:iso19115-3.2018.che:convert/fromISO19139.che'
PARAMETER_GROUP = '42'  # Group ID for XML files
PARAMETER_VALIDATION = False
PARAMETER_PUBLICATION = True
PATH_TO_MD_FILES = r'\\v0t0020a.adr.admin.ch\prod\kogis\igks\geocat\Metadatenapplikation geocat.ch entwickeln und betreiben (463)\Software geocat.ch entwickeln\Betrieb Applikation geocat.ch\XML Backup\20251203_prod\GeocatBackup_20251203-132543\metadata'
UPDATE_DATE_STAMP = True
ASSIGN_TO_CATALOG = True