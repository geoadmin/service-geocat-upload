import requests
from requests.auth import HTTPBasicAuth
import config
import logging
import urllib3
import os
from pathlib import Path
import mimetypes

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

# Temporary directory for attachments
TEMP_ATTACHMENTS_DIR = Path('./temp_attachments')
TEMP_ATTACHMENTS_DIR.mkdir(exist_ok=True)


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


def get_all_metadata_uuids(session, api_url):
    """Retrieve all metadata UUIDs from the catalog."""
    try:
        logger.info(f"Fetching metadata records from {api_url}...")
        
        response = session.get(
            f"{api_url}/search/records/_search",
            headers={"accept": "application/json"},
            params={
                "from": 0,
                "size": 10000,  # Adjust based on your catalog size
                "_source": "uuid"
            },
            verify=False,
            timeout=60
        )
        response.raise_for_status()
        
        data = response.json()
        hits = data.get('hits', {}).get('hits', [])
        uuids = [hit.get('_source', {}).get('uuid') for hit in hits if hit.get('_source', {}).get('uuid')]
        
        logger.info(f"Found {len(uuids)} metadata records")
        return uuids
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching metadata UUIDs: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return []


def get_record_attachments(session, api_url, metadata_uuid):
    """Retrieve attachments for a specific metadata record."""
    try:
        response = session.get(
            f"{api_url}/records/{metadata_uuid}/attachments",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        attachments = response.json()
        return attachments if isinstance(attachments, list) else []
    except requests.exceptions.RequestException as e:
        if hasattr(e, 'response') and e.response is not None and e.response.status_code == 404:
            # No attachments found
            return []
        logger.error(f"Error fetching attachments for {metadata_uuid}: {e}")
        return []


def download_attachment(session, api_url, metadata_uuid, attachment_filename):
    """Download an attachment file from a metadata record."""
    try:
        logger.debug(f"  Downloading: {attachment_filename}")
        
        response = session.get(
            f"{api_url}/records/{metadata_uuid}/attachments/{attachment_filename}",
            verify=False,
            timeout=60,
            stream=True
        )
        response.raise_for_status()
        
        # Create subdirectory for this metadata UUID
        uuid_dir = TEMP_ATTACHMENTS_DIR / metadata_uuid
        uuid_dir.mkdir(exist_ok=True)
        
        # Save to temp directory
        attachment_path = uuid_dir / attachment_filename
        with open(attachment_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        logger.debug(f"  ✓ Downloaded to: {attachment_path}")
        return attachment_path
    except requests.exceptions.RequestException as e:
        logger.error(f"  ✗ Error downloading attachment {attachment_filename}: {e}")
        return None


def upload_attachment_to_dev(session, metadata_uuid, attachment_path):
    """Upload an attachment file to a metadata record in dev environment."""
    attachment_filename = attachment_path.name
    
    try:
        logger.debug(f"  Uploading: {attachment_filename}")
        
        # Determine MIME type
        mime_type, _ = mimetypes.guess_type(attachment_filename)
        if not mime_type:
            mime_type = 'application/octet-stream'
        
        with open(attachment_path, 'rb') as f:
            files = {
                'file': (attachment_filename, f, mime_type)
            }
            
            response = session.put(
                f"{DEV_API_URL}/records/{metadata_uuid}/attachments",
                files=files,
                verify=False,
                timeout=60
            )
            response.raise_for_status()
        
        logger.debug(f"  ✓ Successfully uploaded: {attachment_filename}")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"  ✗ Error uploading attachment '{attachment_filename}': {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"  Response status: {e.response.status_code}")
            logger.error(f"  Response: {e.response.text[:500]}")
        return False


def cleanup_temp_attachments():
    """Clean up temporary attachment files."""
    try:
        logger.info("Cleaning up temporary attachment files...")
        for uuid_dir in TEMP_ATTACHMENTS_DIR.glob('*'):
            if uuid_dir.is_dir():
                for file in uuid_dir.glob('*'):
                    file.unlink()
                uuid_dir.rmdir()
        logger.info("✓ Cleanup completed")
    except Exception as e:
        logger.warning(f"Error during cleanup: {e}")


def main():
    """Main function to sync attachments from prod to dev."""
    logger.info("Starting attachments synchronization from prod to dev...")
    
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
        
        # Get all metadata UUIDs from production
        prod_uuids = get_all_metadata_uuids(prod_session, PROD_API_URL)
        
        if not prod_uuids:
            logger.warning("No metadata records found in production. Exiting.")
            return
        
        # Statistics
        total_records = 0
        records_with_attachments = 0
        total_attachments = 0
        success_count = 0
        error_count = 0
        
        # Process each metadata record
        for idx, uuid in enumerate(prod_uuids, 1):
            logger.info(f"[{idx}/{len(prod_uuids)}] Processing metadata: {uuid}")
            
            # Get attachments from PROD
            prod_attachments = get_record_attachments(prod_session, PROD_API_URL, uuid)
            
            if not prod_attachments:
                logger.debug(f"  No attachments found")
                continue
            
            total_records += 1
            records_with_attachments += 1
            logger.info(f"  Found {len(prod_attachments)} attachment(s)")
            
            # Process each attachment
            for attachment in prod_attachments:
                total_attachments += 1
                
                # Handle different attachment formats
                if isinstance(attachment, dict):
                    filename = attachment.get('filename', attachment.get('name', ''))
                else:
                    filename = str(attachment)
                
                if not filename:
                    logger.warning(f"  Invalid attachment entry: {attachment}")
                    error_count += 1
                    continue
                
                # Download from PROD
                attachment_path = download_attachment(prod_session, PROD_API_URL, uuid, filename)
                if not attachment_path:
                    error_count += 1
                    continue
                
                # Upload to DEV
                if upload_attachment_to_dev(dev_session, uuid, attachment_path):
                    success_count += 1
                else:
                    error_count += 1
        
        # Summary
        logger.info("\n" + "="*60)
        logger.info("SYNCHRONIZATION SUMMARY")
        logger.info("="*60)
        logger.info(f"Total metadata records processed: {len(prod_uuids)}")
        logger.info(f"Records with attachments: {records_with_attachments}")
        logger.info(f"Total attachments found: {total_attachments}")
        logger.info(f"✅ Successfully uploaded: {success_count}")
        logger.info(f"❌ Errors: {error_count}")
        logger.info("="*60)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        # Clean up temporary files
        cleanup_temp_attachments()


if __name__ == '__main__':
    main()