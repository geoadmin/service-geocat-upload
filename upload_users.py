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
    level=logging.DEBUG,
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

# Champs acceptés par l'API PUT
ALLOWED_USER_FIELDS = {
    'addresses', 'emailAddresses', 'enabled', 'groupsEditor',
    'groupsRegisteredUser', 'groupsReviewer', 'groupsUserAdmin',
    'id', 'kind', 'name', 'organisation', 'password', 'profile',
    'surname', 'username'
}

# Mapping des profils vers les champs de groupes
PROFILE_TO_GROUP_FIELD = {
    'RegisteredUser': 'groupsRegisteredUser',
    'Editor': 'groupsEditor',
    'Reviewer': 'groupsReviewer',
    'UserAdmin': 'groupsUserAdmin'
}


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


def get_prod_users(session):
    """Retrieve all users from production."""
    try:
        logger.info("Fetching users from production...")
        
        response = session.get(
            f"{PROD_API_URL}/users",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        users = response.json()
        logger.info(f"Successfully retrieved {len(users)} users from production")
        
        return users
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching users from production: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response text: {e.response.text[:500]}")
        raise


def get_user_groups(session, api_url):
    """Retrieve user-group associations with profiles."""
    try:
        logger.info(f"Fetching user groups from {api_url}...")
        
        response = session.get(
            f"{api_url}/users/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        user_groups = response.json()
        logger.info(f"Successfully retrieved {len(user_groups)} user-group associations")
        
        # Organize by userId
        user_groups_map = {}
        for ug in user_groups:
            if not isinstance(ug, dict):
                continue
            
            user_id = ug.get('userId')
            group_id = ug.get('groupId')
            user_profile = ug.get('userProfile')
            
            if user_id is None or group_id is None or user_profile is None:
                continue
            
            if user_id not in user_groups_map:
                user_groups_map[user_id] = {
                    'groupsRegisteredUser': [],
                    'groupsEditor': [],
                    'groupsReviewer': [],
                    'groupsUserAdmin': []
                }
            
            # Map profile to the correct group field
            group_field = PROFILE_TO_GROUP_FIELD.get(user_profile)
            if group_field and group_id not in user_groups_map[user_id][group_field]:  # ← Changed: removed str()
                user_groups_map[user_id][group_field].append(group_id)  # ← Changed: keep as integer
        
        logger.info(f"Organized groups for {len(user_groups_map)} users")
        return user_groups_map
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching user groups: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return {}


def get_existing_dev_users(session):
    """Get existing users from dev to avoid duplicates."""
    try:
        logger.info("Fetching existing users from dev...")
        response = session.get(
            f"{DEV_API_URL}/users",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        users = response.json()
        logger.info(f"Found {len(users)} existing users in dev")
        
        # Return as dict with username as key for easy lookup
        return {user['username']: user for user in users if isinstance(user, dict) and 'username' in user}
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching existing users from dev: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return {}


def clean_user_data(user_data, user_groups_data):
    """Remove fields not accepted by the API PUT and add group associations."""
    cleaned_data = {}
    removed_fields = []
    
    for key, value in user_data.items():
        if key in ALLOWED_USER_FIELDS:
            cleaned_data[key] = value
        else:
            removed_fields.append(key)
    
    # Add group associations from user_groups_data
    if user_groups_data:
        for group_field in ['groupsRegisteredUser', 'groupsEditor', 'groupsReviewer', 'groupsUserAdmin']:
            if user_groups_data.get(group_field):
                cleaned_data[group_field] = user_groups_data[group_field]
                logger.debug(f"Added {len(user_groups_data[group_field])} groups to {group_field}")
    
    if removed_fields:
        logger.debug(f"Removed fields: {', '.join(removed_fields)}")
    
    return cleaned_data


def upload_user_to_dev(session, user_data, user_groups_data=None):
    """Upload a single user to dev environment with group associations."""
    # Skip if user data is not a dictionary
    if not isinstance(user_data, dict):
        logger.error(f"User data is not a dict: {user_data}")
        return False
    
    username = user_data.get('username', 'Unknown')
    user_name = user_data.get('name', 'Unknown')
    user_id = user_data.get('id')
    
    try:
        logger.info(f"Uploading user '{username}' ({user_name}) to dev...")
        
        # Clean user data and add group associations
        cleaned_user_data = clean_user_data(user_data, user_groups_data)
        
        # Log group memberships
        group_summary = []
        for field in ['groupsRegisteredUser', 'groupsEditor', 'groupsReviewer', 'groupsUserAdmin']:
            if cleaned_user_data.get(field):
                count = len(cleaned_user_data[field])
                profile_name = field.replace('groups', '')
                group_summary.append(f"{profile_name}: {count}")
        
        if group_summary:
            logger.info(f"  Groups: {', '.join(group_summary)}")
        
        # Set default password if missing
        if 'password' not in cleaned_user_data or not cleaned_user_data['password']:
            logger.warning(f"No password for user '{username}', setting default password")
            cleaned_user_data['password'] = 'ChangeMe123!'
        
        response = session.put(
            f"{DEV_API_URL}/users",
            json=cleaned_user_data,
            headers={
                'Content-Type': 'application/json',
                'accept': 'application/json'
            },
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        logger.info(f"✓ Successfully uploaded user '{username}'")
        return True
    except requests.exceptions.RequestException as e:
        logger.error(f"✗ Error uploading user '{username}': {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response: {e.response.text[:500]}")
        return False


def get_user_groups_by_user(session, api_url, user_identifier):
    """Retrieve group associations for a specific user."""
    try:
        response = session.get(
            f"{api_url}/users/{user_identifier}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        
        user_groups = response.json()
        logger.debug(f"Raw groups for user {user_identifier}: {user_groups}")
        
        # Organize groups by profile
        groups_by_profile = {
            'groupsRegisteredUser': [],
            'groupsEditor': [],
            'groupsReviewer': [],
            'groupsUserAdmin': []
        }
        
        for ug in user_groups:
            if not isinstance(ug, dict):
                continue
            
            # The structure is different: groupId and profile are nested in 'id'
            id_obj = ug.get('id', {})
            group_id = id_obj.get('groupId')  # ← Changed: get from nested 'id' object
            user_profile = id_obj.get('profile')  # ← Changed: get from nested 'id' object
            
            if group_id is None or user_profile is None:
                continue
            
            # Map profile to the correct group field
            group_field = PROFILE_TO_GROUP_FIELD.get(user_profile)
            if group_field and group_id not in groups_by_profile[group_field]:
                groups_by_profile[group_field].append(group_id)
                logger.debug(f"Added group {group_id} to {group_field} (profile: {user_profile})")
        
        logger.info(f"Groups organized for user {user_identifier}: {groups_by_profile}")
        return groups_by_profile
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error fetching groups for user {user_identifier}: {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response: {e.response.text[:500]}")
        return {}


def map_group_ids(user_groups_data, groups_mapping):
    """Convert PROD group IDs to DEV group IDs."""
    logger.debug(f"Input user_groups_data: {user_groups_data}")  # ← Added debug
    logger.debug(f"Groups mapping: {groups_mapping}")  # ← Added debug
    
    mapped_groups = {
        'groupsRegisteredUser': [],
        'groupsEditor': [],
        'groupsReviewer': [],
        'groupsUserAdmin': []
    }
    
    for field in ['groupsRegisteredUser', 'groupsEditor', 'groupsReviewer', 'groupsUserAdmin']:
        if field in user_groups_data:
            for prod_group_id in user_groups_data[field]:
                if prod_group_id in groups_mapping:
                    dev_group_id = groups_mapping[prod_group_id]
                    if dev_group_id not in mapped_groups[field]:
                        mapped_groups[field].append(dev_group_id)
                        logger.debug(f"Mapped {field}: PROD {prod_group_id} -> DEV {dev_group_id}")  # ← Added debug
                else:
                    logger.warning(f"⚠️  No mapping found for group ID {prod_group_id} in field {field}")
    
    logger.info(f"Final mapped groups: {mapped_groups}")  # ← Added info
    return mapped_groups


def update_existing_user_groups(session, user_id, username, user_groups_data):
    """Update group associations for an existing user in dev."""
    try:
        logger.info(f"↻ Updating groups for user '{username}' (ID: {user_id})...")
        logger.debug(f"Input groups data: {user_groups_data}")  # ← Added debug
        
        # Get existing user data from dev
        response = session.get(
            f"{DEV_API_URL}/users/{user_id}",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        existing_user = response.json()
        
        # Clean and update user data with new group associations
        cleaned_user_data = clean_user_data(existing_user, user_groups_data)
        cleaned_user_data['id'] = user_id  # Keep the dev user ID
        
        # Log group memberships
        group_summary = []
        for field in ['groupsRegisteredUser', 'groupsEditor', 'groupsReviewer', 'groupsUserAdmin']:
            if cleaned_user_data.get(field):
                count = len(cleaned_user_data[field])
                profile_name = field.replace('groups', '')
                group_summary.append(f"{profile_name}: {count}")
        
        if group_summary:
            logger.info(f"  New groups: {', '.join(group_summary)}")
        else:
            logger.warning(f"  ⚠️  No groups to assign!")  # ← Added warning
        
        # Log the JSON being sent
        logger.debug(f"Sending JSON: {json.dumps(cleaned_user_data, indent=2)}")  # ← Added debug
        
        # Remove password field to avoid changing it
        cleaned_user_data.pop('password', None)
        
        # Update user using PUT /users/{userId} endpoint
        response = session.put(
            f"{DEV_API_URL}/users/{user_id}",
            json=cleaned_user_data,
            headers={
                'Content-Type': 'application/json',
                'accept': 'application/json'
            },
            verify=False,
            timeout=30
        )
        response.raise_for_status()
        logger.info(f"✓ Successfully updated groups for user '{username}'")
        
        # Verify the update
        verify_response = session.get(
            f"{DEV_API_URL}/users/{user_id}",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        verify_response.raise_for_status()
        updated_user = verify_response.json()
        logger.debug(f"Verified groups after update: {updated_user.get('groupsEditor', [])} (Editor), "
                    f"{updated_user.get('groupsReviewer', [])} (Reviewer), "
                    f"{updated_user.get('groupsUserAdmin', [])} (UserAdmin)")  # ← Added verification
        
        return True
        
    except requests.exceptions.RequestException as e:
        logger.error(f"✗ Error updating groups for user '{username}': {e}")
        if hasattr(e, 'response') and e.response is not None:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response: {e.response.text[:500]}")
        return False


def get_groups_mapping(prod_session, dev_session):
    """Create a mapping between prod and dev group IDs based on group names."""
    try:
        # Get groups from PROD
        logger.info("Fetching groups from PROD...")
        prod_response = prod_session.get(
            f"{PROD_API_URL}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        prod_response.raise_for_status()
        prod_groups = prod_response.json()
        
        # Get groups from DEV
        logger.info("Fetching groups from DEV...")
        dev_response = dev_session.get(
            f"{DEV_API_URL}/groups",
            headers={"accept": "application/json"},
            verify=False,
            timeout=30
        )
        dev_response.raise_for_status()
        dev_groups = dev_response.json()
        
        # Create mapping: prod_group_id -> dev_group_id based on name
        mapping = {}
        dev_groups_by_name = {g['name']: g['id'] for g in dev_groups if 'name' in g and 'id' in g}
        
        for prod_group in prod_groups:
            if 'name' not in prod_group or 'id' not in prod_group:
                continue
            
            prod_id = prod_group['id'] 
            group_name = prod_group['name']
            
            if group_name in dev_groups_by_name:
                dev_id = dev_groups_by_name[group_name] 
                mapping[prod_id] = dev_id
                logger.debug(f"Mapped group '{group_name}': PROD {prod_id} -> DEV {dev_id}")
            else:
                logger.warning(f"⚠️  Group '{group_name}' (ID {prod_id}) not found in DEV")
        
        logger.info(f"Created mapping for {len(mapping)} groups")
        return mapping
        
    except requests.exceptions.RequestException as e:
        logger.error(f"Error creating groups mapping: {e}")
        return {}


def map_group_ids(user_groups_data, groups_mapping):
    """Convert PROD group IDs to DEV group IDs."""
    logger.debug(f"Input user_groups_data: {user_groups_data}")  # ← Added debug
    logger.debug(f"Groups mapping: {groups_mapping}")  # ← Added debug
    
    mapped_groups = {
        'groupsRegisteredUser': [],
        'groupsEditor': [],
        'groupsReviewer': [],
        'groupsUserAdmin': []
    }
    
    for field in ['groupsRegisteredUser', 'groupsEditor', 'groupsReviewer', 'groupsUserAdmin']:
        if field in user_groups_data:
            for prod_group_id in user_groups_data[field]:
                if prod_group_id in groups_mapping:
                    dev_group_id = groups_mapping[prod_group_id]
                    if dev_group_id not in mapped_groups[field]:
                        mapped_groups[field].append(dev_group_id)
                        logger.debug(f"Mapped {field}: PROD {prod_group_id} -> DEV {dev_group_id}")  # ← Added debug
                else:
                    logger.warning(f"⚠️  No mapping found for group ID {prod_group_id} in field {field}")
    
    logger.info(f"Final mapped groups: {mapped_groups}")  # ← Added info
    return mapped_groups


def main():
    """Main function to sync users from prod to dev."""
    logger.info("Starting user synchronization from prod to dev...")
    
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
        
        # Create groups mapping between PROD and DEV
        logger.info("Creating groups mapping between PROD and DEV...")
        groups_mapping = get_groups_mapping(prod_session, dev_session)
        
        if not groups_mapping:
            logger.error("Failed to create groups mapping. Exiting.")
            return
        
        # Get users from production
        prod_users = get_prod_users(prod_session)
        
        if not prod_users:
            logger.warning("No users retrieved from production. Exiting.")
            return
        
        # Get existing users from dev
        existing_dev_users = get_existing_dev_users(dev_session)
        
        # Upload users
        success_count = 0
        skip_count = 0
        update_count = 0
        error_count = 0
        
        for user in prod_users:
            # Skip if user is not a dictionary
            if not isinstance(user, dict):
                logger.warning(f"Skipping invalid user data: {user}")
                continue
            
            username = user.get('username')
            user_name = user.get('name', 'Unknown')
            user_id = user.get('id')
            
            if not username:
                logger.warning(f"User without username: {user}")
                continue
            
            # Check if user already exists in dev
            if username in existing_dev_users:
                existing_user = existing_dev_users[username]
                dev_user_id = existing_user.get('id')
                
                # Get groups for this user from PROD
                logger.info(f"Fetching groups for user '{username}' from production...")
                user_groups_data = get_user_groups_by_user(prod_session, PROD_API_URL, user_id)
                
                # Map PROD group IDs to DEV group IDs
                mapped_groups = map_group_ids(user_groups_data, groups_mapping)
                
                # Update groups in dev
                if update_existing_user_groups(dev_session, dev_user_id, username, mapped_groups):
                    update_count += 1
                else:
                    error_count += 1
                continue
            
            # Get group associations for new user
            logger.info(f"Fetching groups for new user '{username}' from production...")
            user_groups_data = get_user_groups_by_user(prod_session, PROD_API_URL, user_id)
            
            # Map PROD group IDs to DEV group IDs
            mapped_groups = map_group_ids(user_groups_data, groups_mapping)
            
            # Upload user with groups
            if upload_user_to_dev(dev_session, user_data=user, user_groups_data=mapped_groups):
                success_count += 1
            else:
                error_count += 1
        
        # Summary
        logger.info("\n" + "="*50)
        logger.info("SYNCHRONIZATION SUMMARY")
        logger.info("="*50)
        logger.info(f"Total users in production: {len(prod_users)}")
        logger.info(f"Successfully created: {success_count}")
        logger.info(f"Successfully updated: {update_count}")
        logger.info(f"Errors: {error_count}")
        logger.info(f"Groups mapped: {len(groups_mapping)}")
        logger.info("="*50)
        
        if success_count > 0:
            logger.warning("\n⚠️  IMPORTANT: Default password 'ChangeMe123!' has been set for new users without passwords!")
            logger.warning("⚠️  Please ask users to change their passwords after first login.")
        
    except Exception as e:
        logger.error(f"Fatal error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()