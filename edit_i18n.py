import requests
from requests.auth import HTTPBasicAuth
import config
import logging
import urllib3
import json
from pathlib import Path

# Disable SSL warnings
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# URLs
PROD_API_URL = 'https://www.geocat.ch/geonetwork/srv/api'
DEV_API_URL = 'https://geocat-dev.dev.bgdi.ch/geonetwork/srv/api'

# Proxies configuration
proxies = {
    'http': config.PROXY_HTTP,
    'https': config.PROXY_HTTPS
} if config.PROXY_HTTP or config.PROXY_HTTPS else None


def create_authenticated_session(api_url, username, password):
    """Create an authenticated session with XSRF token."""
    session = requests.Session()
    session.auth = (username, password)
    
    if proxies:
        session.proxies.update(proxies)
        logger.info(f"Using proxies: {session.proxies}")
    
    try:
        response = session.get(
            f"{api_url}/me",
            headers={"accept": "application/json"},
            verify=False
        )
        response.raise_for_status()
        xsrf_token = response.cookies.get("XSRF-TOKEN")
        session.headers.update({
            "X-XSRF-TOKEN": xsrf_token,
            "accept": "application/json"
        })
        logger.info(f"Authenticated successfully on {api_url}")
        return session
    except Exception as e:
        logger.error(f"Authentication failed on {api_url}: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response content: {e.response.content}")
        raise


def get_translations_from_prod(session):
    """Retrieve UI translations from production."""
    try:
        logger.info("Fetching UI translations from PROD...")
        
        response = session.get(
            f"{PROD_API_URL}/i18n/db/translations",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        translations = response.json()
        logger.info(f"Successfully retrieved {len(translations)} translations from PROD")
        return translations
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching translations from PROD: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return None


def load_translations_from_file(file_path):
    """Load translations from a JSON file."""
    try:
        logger.info(f"Loading translations from file: {file_path}")
        with open(file_path, 'r', encoding='utf-8') as f:
            translations = json.load(f)
        logger.info(f"Successfully loaded {len(translations)} translations from file")
        return translations
    except Exception as e:
        logger.error(f"Error loading translations from file: {e}")
        return None


def upload_translations_to_dev(session, translations):
    """Upload UI translations to DEV environment."""
    try:
        logger.info(f"Uploading {len(translations)} translations to DEV...")
        
        # Clean translations: remove $$hashKey if present
        cleaned_translations = []
        for trans in translations:
            if isinstance(trans, dict):
                cleaned_trans = {k: v for k, v in trans.items() if k != '$$hashKey'}
                cleaned_translations.append(cleaned_trans)
            else:
                cleaned_translations.append(trans)
        
        response = session.put(
            f"{DEV_API_URL}/i18n/db/translations",
            json=cleaned_translations,
            headers={
                'Content-Type': 'application/json',
                'accept': 'application/json'
            },
            verify=False,
            timeout=60
        )
        response.raise_for_status()
        
        logger.info(f"✅ Successfully uploaded translations to DEV")
        logger.info(f"Response status: {response.status_code}")
        
        # Verify upload
        verify_response = session.get(
            f"{DEV_API_URL}/i18n/db/custom",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        verify_response.raise_for_status()
        custom_translations = verify_response.json()
        logger.info(f"Verification: {len(custom_translations)} custom translations found in DEV")
        
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"✗ Error uploading translations to DEV: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response: {e.response.text[:1000]}")
        return False


def main():
    """Main function to sync UI translations from prod to dev."""
    logger.info("Starting UI translations synchronization...")
    
    try:
        # Option 1: Load from file
        translations_file = Path('./ui_translation.json')
        if translations_file.exists():
            logger.info("Using translations from local file...")
            translations = load_translations_from_file(translations_file)
        else:
            # Option 2: Fetch from PROD
            logger.info("Fetching translations from PROD...")
            
            # Create authenticated session for PROD
            prod_session = create_authenticated_session(
                PROD_API_URL,
                config.GEOCAT_USERNAME,
                config.PASSWORDS['PROD']
            )
            
            translations = get_translations_from_prod(prod_session)
        
        if not translations:
            logger.error("No translations to upload. Exiting.")
            return
        
        # Create authenticated session for DEV
        logger.info("Authenticating on DEV...")
        dev_session = create_authenticated_session(
            DEV_API_URL,
            config.GEOCAT_USERNAME,
            config.PASSWORDS['DEV']
        )
        
        # Upload translations to DEV
        success = upload_translations_to_dev(dev_session, translations)
        
        # Summary
        logger.info("\n" + "="*60)
        logger.info("SYNCHRONIZATION SUMMARY")
        logger.info("="*60)
        logger.info(f"Total translations: {len(translations)}")
        logger.info(f"Status: {'✅ SUCCESS' if success else '❌ FAILED'}")
        logger.info("="*60)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()