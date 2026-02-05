import requests
from requests.auth import HTTPBasicAuth
import config
import logging
import urllib3
import os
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

# Temporary directory for logos
TEMP_LOGOS_DIR = Path('./temp_logos')
TEMP_LOGOS_DIR.mkdir(exist_ok=True)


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
        if response is not None:
            logger.error(f"Response content: {response.content}")
        raise


def get_prod_logos(session):
    """Retrieve list of logos from production."""
    try:
        logger.info("Fetching logos list from production...")
        
        response = session.get(
            f"{PROD_API_URL}/logos",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        logos = response.json()
        logger.info(f"Successfully retrieved {len(logos)} logos from production")
        
        # Debug: afficher la structure
        if logos:
            logger.info(f"First logo sample: {logos[0]}")
        
        return logos
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching logos from production: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response text: {e.response.text[:500]}")
        raise


def download_logo(session, logo_filename):
    """Download a logo file from production."""
    try:
        logger.info(f"Downloading logo: {logo_filename}")
        
        response = session.get(
            f"{PROD_API_URL}/logos/{logo_filename}",
            verify=False,
            timeout=30,
            stream=True
        )
        response.raise_for_status()
        
        # Save to temp directory
        logo_path = TEMP_LOGOS_DIR / logo_filename
        with open(logo_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        logger.info(f"✓ Downloaded logo to: {logo_path}")
        return logo_path
    except requests.exceptions.RequestException as e:
        logger.error(f"✗ Error downloading logo {logo_filename}: {e}")
        return None


def get_existing_dev_logos(session):
    """Get existing logos from dev to avoid duplicates."""
    try:
        logger.info("Fetching existing logos from dev...")
        response = session.get(
            f"{DEV_API_URL}/logos",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        logos = response.json()
        logger.info(f"Found {len(logos)} existing logos in dev")
        
        # Return as set of filenames for easy lookup
        return set(logos) if isinstance(logos, list) else set()
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching existing logos from dev: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return set()


def upload_logo_to_dev(session, logo_path):
    """Upload a logo file to dev environment."""
    logo_filename = logo_path.name
    
    try:
        logger.info(f"Uploading logo '{logo_filename}' to dev...")
        
        with open(logo_path, 'rb') as f:
            files = {
                'file': (logo_filename, f, 'image/png')
            }
            
            response = session.post(
                f"{DEV_API_URL}/logos",
                files=files,
                verify=False,
                timeout=30
            )
            response.raise_for_status()
        
        logger.info(f"✓ Successfully uploaded logo '{logo_filename}'")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"✗ Error uploading logo '{logo_filename}': {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response text: {e.response.text[:500]}")
        return False


def cleanup_temp_logos():
    """Clean up temporary logo files."""
    try:
        logger.info("Cleaning up temporary logo files...")
        for file in TEMP_LOGOS_DIR.glob('*'):
            file.unlink()
        logger.info("✓ Cleanup completed")
    except Exception as e:
        logger.warning(f"Error during cleanup: {e}")


def main():
    """Main function to sync logos from prod to dev."""
    logger.info("Starting logo synchronization from prod to dev...")
    
    try:
        # Create authenticated session for PROD
        logger.info("Authenticating on production...")
        prod_session = create_authenticated_session(
            PROD_API_URL,
            config.GEOCAT_USERNAME,
            config.PASSWORDS['PROD']
        )
        
        # Create authenticated session for DEV
        logger.info("Authenticating on dev...")
        dev_session = create_authenticated_session(
            DEV_API_URL,
            config.GEOCAT_USERNAME,
            config.PASSWORDS['DEV']  
        )
        
        # Get logos from production
        prod_logos = get_prod_logos(prod_session)
        
        if not prod_logos:
            logger.warning("No logos retrieved from production. Exiting.")
            return
        
        # Get existing logos from dev
        existing_dev_logos = get_existing_dev_logos(dev_session)
        
        # Upload logos
        success_count = 0
        skip_count = 0
        error_count = 0
        
        for logo in prod_logos:
            # Handle both string and dict formats
            if isinstance(logo, dict):
                logo_filename = logo.get('filename', logo.get('name', ''))
            else:
                logo_filename = logo
            
            if not logo_filename:
                logger.warning(f"Invalid logo entry: {logo}")
                continue
            
            # Check if logo already exists in dev
            if logo_filename in existing_dev_logos:
                logger.info(f"⊘ Logo '{logo_filename}' already exists in dev, skipping...")
                skip_count += 1
                continue
            
            # Download logo from prod
            logo_path = download_logo(prod_session, logo_filename)
            if not logo_path:
                error_count += 1
                continue
            
            # Upload logo to dev
            if upload_logo_to_dev(dev_session, logo_path):
                success_count += 1
            else:
                error_count += 1
        
        # Summary
        logger.info("\n" + "="*50)
        logger.info("SYNCHRONIZATION SUMMARY")
        logger.info("="*50)
        logger.info(f"Total logos in production: {len(prod_logos)}")
        logger.info(f"Successfully uploaded: {success_count}")
        logger.info(f"Skipped (already exist): {skip_count}")
        logger.info(f"Errors: {error_count}")
        logger.info("="*50)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # Clean up temporary files
        cleanup_temp_logos()


if __name__ == '__main__':
    main()