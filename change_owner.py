import os
import json
import logging
import sys
import csv
import urllib3
import requests
import config
import time

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

PROD_API_URL = config.API_URLS['PROD']
DEV_API_URL = config.API_URLS['DEV']


def create_session(api_url, username, password):
    """Create authenticated session with XSRF token."""
    s = requests.Session()
    s.auth = (username, password)
    
    if config.PROXY_HTTP or config.PROXY_HTTPS:
        s.proxies.update({
            "http": config.PROXY_HTTP or "",
            "https": config.PROXY_HTTPS or ""
        })
    
    # Get XSRF token
    r = s.get(
        f"{api_url}/me",
        headers={"accept": "application/json"},
        verify=False,
        timeout=30
    )
    xsrf = r.cookies.get("XSRF-TOKEN")
    s.headers.update({
        "X-XSRF-TOKEN": xsrf,
        "accept": "application/json"
    })
    logger.info(f"Authenticated successfully on {api_url}")
    return s


def load_prod_owners_from_json(filepath='owners.json'):
    """Load PROD owners from the JSON file downloaded from Swagger."""
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            owners = json.load(f)
        
        logger.info(f"Loaded {len(owners)} owners from {filepath}")
        
        # Create mapping: owner_id -> username
        prod_owners_by_id = {}
        for owner in owners:
            owner_id = str(owner.get('id'))
            name = owner.get('name', '')
            
            # Extract username from "Name (username)" format
            username = None
            if '(' in name and ')' in name:
                username = name.split('(')[-1].rstrip(')')
            
            prod_owners_by_id[owner_id] = {
                'username': username,
                'full_name': name,
                'records': owner.get('records', 0)
            }
        
        logger.info(f"Indexed {len(prod_owners_by_id)} PROD owners")
        return prod_owners_by_id
        
    except Exception as e:
        logger.error(f"Error loading owners from JSON: {e}")
        return {}


def get_all_metadata_from_csv(filepath='updatedmetadata.csv'):
    """Load metadata UUIDs from CSV file."""
    try:
        metadata_list = []
        with open(filepath, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f)
            for row in reader:
                uuid = row.get('uuid', '').strip()
                if not uuid:
                    uuid = row.get('Metadata ID', '').strip()
                if uuid:
                    metadata_list.append({'uuid': uuid})
        
        logger.info(f"Loaded {len(metadata_list)} UUIDs from {filepath}")
        return metadata_list
    except Exception as e:
        logger.error(f"Error loading UUIDs from CSV: {e}")
        return []


def get_metadata_info_from_prod(prod_session, metadata_uuid):
    """Get owner and group information from PROD using ElasticSearch."""
    try:
        response = prod_session.post(
            f"{PROD_API_URL}/search/records/_search",
            json={
                "query": {"term": {"uuid": metadata_uuid}},
                "_source": ["owner", "groupOwner", "uuid"],
                "size": 1
            },
            headers={"accept": "application/json", "Content-Type": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        search_results = response.json()
        hits = search_results.get('hits', {}).get('hits', [])
        
        if not hits:
            logger.warning(f"No metadata found in PROD for {metadata_uuid}")
            return None, None
        
        metadata = hits[0]['_source']
        owner_id = str(metadata.get('owner')) if metadata.get('owner') else None
        group_id = str(metadata.get('groupOwner')) if metadata.get('groupOwner') and str(metadata.get('groupOwner')) != '0' else None
        
        logger.debug(f"Found PROD owner {owner_id} and group {group_id} for {metadata_uuid}")
        return owner_id, group_id
        
    except Exception as e:
        logger.error(f"Error fetching PROD info for {metadata_uuid}: {e}")
        return None, None


def get_dev_users(dev_session):
    """Get all users from DEV and create username -> ID mapping."""
    try:
        response = dev_session.get(
            f"{DEV_API_URL}/users",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        dev_users = response.json()
        
        logger.info(f"Found {len(dev_users)} users in DEV")
        
        # Create mapping: username -> user_id
        dev_users_by_username = {}
        for user in dev_users:
            user_id = str(user.get('id'))
            username = user.get('username')
            if username and user_id:
                dev_users_by_username[username] = user_id
        
        logger.info(f"Indexed {len(dev_users_by_username)} DEV users by username")
        return dev_users_by_username
        
    except Exception as e:
        logger.error(f"Error getting DEV users: {e}")
        return {}


def get_group_mapping(prod_session, dev_session):
    """Create a mapping between PROD and DEV group IDs based on group name."""
    try:
        logger.info("Creating group mapping between PROD and DEV...")
        
        # Get groups from PROD
        prod_response = prod_session.get(
            f"{PROD_API_URL}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        prod_response.raise_for_status()
        prod_groups = prod_response.json()
        
        # Get groups from DEV
        dev_response = dev_session.get(
            f"{DEV_API_URL}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        dev_response.raise_for_status()
        dev_groups = dev_response.json()
        
        logger.info(f"Found {len(prod_groups)} groups in PROD and {len(dev_groups)} groups in DEV")
        
        # Create mappings
        group_mapping = {}
        prod_groups_by_id = {}
        dev_groups_by_name = {g['name']: str(g['id']) for g in dev_groups if 'name' in g and 'id' in g}
        
        for prod_group in prod_groups:
            if 'name' not in prod_group or 'id' not in prod_group:
                continue
            
            prod_id = str(prod_group['id'])
            group_name = prod_group['name']
            prod_groups_by_id[prod_id] = group_name
            
            if group_name in dev_groups_by_name:
                dev_id = dev_groups_by_name[group_name]
                group_mapping[prod_id] = dev_id
        
        logger.info(f"Created group mapping for {len(group_mapping)}/{len(prod_groups)} groups")
        return group_mapping, prod_groups_by_id
        
    except Exception as e:
        logger.error(f"Error creating group mapping: {e}")
        return {}, {}


def transfer_ownership(dev_session, metadata_uuid, dev_user_id, dev_group_id):
    """Transfer ownership of a metadata record in DEV."""
    try:
        params = {'userIdentifier': dev_user_id}
        if dev_group_id:
            params['groupIdentifier'] = dev_group_id
        
        response = dev_session.put(
            f"{DEV_API_URL}/records/{metadata_uuid}/ownership",
            params=params,
            verify=False,
            timeout=30
        )
        
        # Accept both 204 (No Content) and 201 (Created) as success
        if response.status_code in [200, 201, 204]:
            # Parse the report if available
            if response.status_code == 201 and response.text:
                try:
                    report = response.json()
                    errors = report.get('numberOfRecordsWithErrors', 0)
                    if errors > 0:
                        logger.warning(f"⚠️  Transfer completed with {errors} errors")
                        return False
                except:
                    pass
            
            logger.info(f"✅ Transferred ownership to user {dev_user_id}" + 
                       (f" and group {dev_group_id}" if dev_group_id else ""))
            return True
        else:
            # Only log as error if status is not success-like
            error_msg = f"HTTP {response.status_code}"
            try:
                error_detail = response.json()
                error_msg += f": {error_detail.get('message', error_detail)}"
            except:
                error_msg += f": {response.text[:100]}"
            
            logger.warning(f"⚠️  Failed to transfer ownership: {error_msg}")
            return False
        
    except requests.exceptions.HTTPError as e:
        error_msg = f"HTTP {e.response.status_code}"
        try:
            error_detail = e.response.json()
            error_msg += f": {error_detail.get('message', error_detail)}"
        except:
            error_msg += f": {e.response.text[:100]}"
        logger.warning(f"⚠️  Failed to transfer ownership: {error_msg}")
        return False
        
    except Exception as e:
        logger.warning(f"⚠️  Failed to transfer ownership: {e}")
        return False


def export_to_csv(metadata_list, filename='ownership_transfer_results.csv'):
    """Export metadata ownership info to CSV."""
    try:
        with open(filename, 'w', newline='', encoding='utf-8') as f:
            fieldnames = ['uuid', 'prod_owner_id', 'prod_owner_username', 'prod_group_id', 
                         'dev_owner_id', 'dev_group_id', 'status']
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            
            for item in metadata_list:
                writer.writerow({
                    'uuid': item.get('uuid', ''),
                    'prod_owner_id': item.get('prod_owner_id', ''),
                    'prod_owner_username': item.get('prod_owner_username', ''),
                    'prod_group_id': item.get('prod_group_id', ''),
                    'dev_owner_id': item.get('dev_owner_id', ''),
                    'dev_group_id': item.get('dev_group_id', ''),
                    'status': item.get('status', 'Unknown')
                })
        
        logger.info(f"Exported results to {filename}")
    except Exception as e:
        logger.error(f"Error exporting to CSV: {e}")


def main():
    logger.info("Starting ownership transfer from PROD to DEV...")
    
    try:
        # Load PROD owners from JSON file
        prod_owners_by_id = load_prod_owners_from_json('owners.json')
        if not prod_owners_by_id:
            logger.error("Failed to load PROD owners from JSON. Exiting.")
            return
        
        # Load metadata UUIDs from CSV
        metadata_list = get_all_metadata_from_csv('updatedmetadata.csv')
        if not metadata_list:
            logger.error("No metadata found in CSV. Exiting.")
            return
        
        # Authenticate on both environments
        logger.info("Authenticating on PROD and DEV...")
        prod_session = create_session(PROD_API_URL, config.GEOCAT_USERNAME, config.PASSWORDS['PROD'])
        dev_session = create_session(DEV_API_URL, config.GEOCAT_USERNAME, config.PASSWORDS['DEV'])
        
        # Get DEV users and create user mapping
        dev_users_by_username = get_dev_users(dev_session)
        
        # Create user mapping: PROD ID -> DEV ID (based on username)
        user_mapping = {}
        for prod_id, owner_info in prod_owners_by_id.items():
            username = owner_info['username']
            if username and username in dev_users_by_username:
                dev_id = dev_users_by_username[username]
                user_mapping[prod_id] = dev_id
                logger.debug(f"Mapped user '{username}': PROD {prod_id} -> DEV {dev_id}")
        
        logger.info(f"Created user mapping for {len(user_mapping)}/{len(prod_owners_by_id)} PROD owners")
        
        # Get group mapping
        group_mapping, prod_groups_by_id = get_group_mapping(prod_session, dev_session)
        
        # Process each metadata
        success = 0
        skipped_no_owner = 0
        skipped_no_mapping = 0
        errors = 0
        
        for idx, metadata in enumerate(metadata_list, 1):
            uuid = metadata['uuid']
            
            # Progress indicator every 100 records
            if idx % 100 == 0:
                logger.info(f"Progress: {idx}/{len(metadata_list)} - Success: {success}, Skipped: {skipped_no_owner + skipped_no_mapping}, Errors: {errors}")
            
            logger.info(f"[{idx}/{len(metadata_list)}] Processing {uuid}")
            
            try:
                # Get owner info from PROD
                prod_owner_id, prod_group_id = get_metadata_info_from_prod(prod_session, uuid)
                
                metadata['prod_owner_id'] = prod_owner_id
                metadata['prod_group_id'] = prod_group_id
                
                if not prod_owner_id:
                    logger.debug(f"No owner in PROD for {uuid} — skipping")
                    metadata['status'] = 'No PROD owner'
                    skipped_no_owner += 1
                    continue
                
                # Get username from owners.json
                owner_info = prod_owners_by_id.get(prod_owner_id, {})
                prod_username = owner_info.get('username', f'Unknown_{prod_owner_id}')
                metadata['prod_owner_username'] = prod_username
                
                # Map to DEV IDs
                dev_owner_id = user_mapping.get(prod_owner_id)
                dev_group_id = group_mapping.get(prod_group_id) if prod_group_id else None
                
                metadata['dev_owner_id'] = dev_owner_id
                metadata['dev_group_id'] = dev_group_id
                
                if not dev_owner_id:
                    logger.debug(f"PROD owner '{prod_username}' (ID {prod_owner_id}) has no mapping in DEV — skipping")
                    metadata['status'] = f'No DEV mapping for user {prod_username}'
                    skipped_no_mapping += 1
                    continue
                
                # Transfer ownership
                if transfer_ownership(dev_session, uuid, dev_owner_id, dev_group_id):
                    metadata['status'] = 'Success'
                    success += 1
                else:
                    metadata['status'] = 'Transfer failed'
                    errors += 1
                
                # Small delay to avoid overwhelming the API
                time.sleep(0.1)
                    
            except Exception as e:
                logger.error(f"Error processing {uuid}: {e}")
                metadata['status'] = f'Error: {str(e)[:50]}'
                errors += 1
        
        # Export results
        export_to_csv(metadata_list)
        
        # Summary
        logger.info("\n" + "="*60)
        logger.info("OWNERSHIP TRANSFER SUMMARY")
        logger.info("="*60)
        logger.info(f"Total metadata: {len(metadata_list)}")
        logger.info(f"✅ Successfully transferred: {success}")
        logger.info(f"⊘ Skipped (no PROD owner): {skipped_no_owner}")
        logger.info(f"⊘ Skipped (no DEV mapping): {skipped_no_mapping}")
        logger.info(f"❌ Errors: {errors}")
        logger.info("="*60)
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == "__main__":
    main()