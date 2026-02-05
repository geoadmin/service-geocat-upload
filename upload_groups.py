import requests
from requests.auth import HTTPBasicAuth
import config
import logging
import urllib3
import json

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
        if response is not None:
            logger.error(f"Response content: {response.content}")
        raise


def get_prod_groups(session):
    """Retrieve all groups from production."""
    try:
        logger.info("Fetching groups from production...")
        
        response = session.get(
            f"{PROD_API_URL}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        logger.info(f"Response status: {response.status_code}")
        logger.info(f"Response content-type: {response.headers.get('content-type')}")
        
        groups = response.json()
        
        # Debug: afficher la structure de la réponse
        logger.info(f"Type of response: {type(groups)}")
        if groups:
            logger.info(f"First item type: {type(groups[0])}")
            logger.info(f"First item sample: {groups[0] if isinstance(groups[0], str) else json.dumps(groups[0], indent=2)[:200]}")
        
        logger.info(f"Successfully retrieved {len(groups)} groups from production")
        return groups
    except requests.exceptions.JSONDecodeError as e:
        logger.error(f"JSON decode error: {e}")
        logger.error(f"Response text: {response.text[:500]}")
        raise
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching groups from production: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response text: {e.response.text[:500]}")
        raise


def get_existing_dev_groups(session):
    """Get existing groups from dev to avoid duplicates."""
    try:
        logger.info("Fetching existing groups from dev...")
        response = session.get(
            f"{DEV_API_URL}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        groups = response.json()
        logger.info(f"Found {len(groups)} existing groups in dev")
        
        # Debug: afficher la structure
        if groups:
            logger.info(f"Dev group sample: {json.dumps(groups[0], indent=2)[:200] if isinstance(groups[0], dict) else groups[0]}")
        
        return {group['id']: group for group in groups if isinstance(group, dict)}
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching existing groups from dev: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return {}


def upload_group_to_dev(session, group_data):
    """Upload a single group to dev environment."""
    # Handle both dict and string formats
    if isinstance(group_data, str):
        logger.error(f"Group data is a string, not a dict: {group_data}")
        return False
    
    group_name = group_data.get('name', {})
    if isinstance(group_name, dict):
        group_name = group_name.get('en', group_name.get('fr', 'Unknown'))
    
    group_id = group_data.get('id')
    
    try:
        logger.info(f"Uploading group '{group_name}' (ID: {group_id}) to dev...")
        
        response = session.put(
            f"{DEV_API_URL}/groups",
            json=group_data,
            headers={
                'Content-Type': 'application/json',
                'accept': 'application/json'
            },
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        logger.info(f"✓ Successfully uploaded group '{group_name}'")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"✗ Error uploading group '{group_name}': {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response: {e.response.text[:500]}")
        return False


def main():
    """Main function to sync groups from prod to dev."""
    logger.info("Starting group synchronization from prod to dev...")
    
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
        
        # Get groups from production
        prod_groups = get_prod_groups(prod_session)
        
        if not prod_groups:
            logger.warning("No groups retrieved from production. Exiting.")
            return
        
        # Get existing groups from dev
        existing_dev_groups = get_existing_dev_groups(dev_session)
        
        # Upload groups
        success_count = 0
        skip_count = 0
        error_count = 0
        
        for group in prod_groups:
            # Skip if group is not a dictionary
            if not isinstance(group, dict):
                logger.warning(f"Skipping invalid group data: {group}")
                continue
            
            group_id = group.get('id')
            group_name = group.get('name', {})
            if isinstance(group_name, dict):
                group_name = group_name.get('en', group_name.get('fr', 'Unknown'))
            
            # Check if group already exists in dev
            if group_id in existing_dev_groups:
                logger.info(f"⊘ Group '{group_name}' (ID: {group_id}) already exists in dev, skipping...")
                skip_count += 1
                continue
            
            # Upload group
            if upload_group_to_dev(dev_session, group_data=group):
                success_count += 1
            else:
                error_count += 1
        
        # Summary
        logger.info("\n" + "="*50)
        logger.info("SYNCHRONIZATION SUMMARY")
        logger.info("="*50)
        logger.info(f"Total groups in production: {len(prod_groups)}")
        logger.info(f"Successfully uploaded: {success_count}")
        logger.info(f"Skipped (already exist): {skip_count}")
        logger.info(f"Errors: {error_count}")
        logger.info("="*50)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()