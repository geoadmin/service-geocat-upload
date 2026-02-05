import os
import requests
import json
import logging
import datetime
import urllib3
import sys

# Désactiver les avertissements SSL
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Configuration du logger avec flush immédiat
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
# Force le flush après chaque log
for handler in logging.root.handlers:
    handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    if isinstance(handler, logging.StreamHandler):
        handler.stream = sys.stdout

def upload_md(
    GEOCAT_USERNAME,
    GEOCAT_PASSWORD,
    PATH_TO_MD_FILES,
    API_URL,
    PARAMETER_UUID_PROCESSING,
    TRANSFORMATION_TO_ECH0271,
    PARAMETER_GROUP,
    ASSIGN_TO_CATALOG,
    PARAMETER_VALIDATION,
    PARAMETER_PUBLICATION,
    UPDATE_DATE_STAMP,
    PROXY_HTTP,
    PROXY_HTTPS
):
    session = requests.Session()
    session.auth = (GEOCAT_USERNAME, GEOCAT_PASSWORD)

    # Use proxies passed as parameters or default to empty strings
    http_proxy = PROXY_HTTP or ""
    https_proxy = PROXY_HTTPS or ""
    if http_proxy or https_proxy:
        session.proxies.update({
            "http": http_proxy,
            "https": https_proxy
        })
        logging.info(f"Using proxies: {session.proxies}")
        sys.stdout.flush()

    response = None
    try:
        response = session.get(
            f"{API_URL}/me", 
            headers={"accept": "application/json"},
            verify=False
        )
        response.raise_for_status()
        xsrf_token = response.cookies.get("XSRF-TOKEN")
        session.headers.update({
            "X-XSRF-TOKEN": xsrf_token,
            "accept": "application/json"
        })
        logging.info("Authenticated successfully on DEV.")
        sys.stdout.flush()
    except Exception as e:
        logging.error(f"Authentication failed: {e}")
        sys.stdout.flush()
        if response is not None:
            logging.error(f"Response content: {response.content}")
            sys.stdout.flush()
        return

    xml_files = [
        os.path.join(PATH_TO_MD_FILES, f)
        for f in os.listdir(PATH_TO_MD_FILES)
        if f.lower().endswith('.xml')
    ]

    if not xml_files:
        logging.warning("No XML files found in the directory.")
    else:
        for xml_file in xml_files:
            logging.info(f"Uploading XML: {xml_file}")
            response = None
            try:
                with open(xml_file, 'rb') as f:
                    response = session.post(
                        f"{API_URL}/records",
                        files={'file': (xml_file, f, 'text/xml')},
                        params={
                            'metadataType': 'METADATA',
                            'uuidProcessing': PARAMETER_UUID_PROCESSING,
                            'transformWith': TRANSFORMATION_TO_ECH0271,
                            'group': PARAMETER_GROUP,
                            'rejectIfInvalid': PARAMETER_VALIDATION,
                            'publishToAll': PARAMETER_PUBLICATION,
                            'changeDate': UPDATE_DATE_STAMP,
                        },
                        verify=False
                    )
                    response.raise_for_status()
                    upload_response = response.json()
                    logging.info(f"Upload response: {json.dumps(upload_response, indent=2)}")
                    
            except Exception as e:
                logging.error(f"Error processing {xml_file}: {e}")
                if response is not None:
                    logging.error(f"Response content: {response.content}")

    # Process MEF files
    mef_files = [
        os.path.join(PATH_TO_MD_FILES, f)
        for f in os.listdir(PATH_TO_MD_FILES)
        if f.lower().endswith('.zip')
    ]

    if not mef_files:
        logging.warning("No MEF files found in the directory.")
        sys.stdout.flush()
        return

    logging.info(f"Found {len(mef_files)} MEF file(s) to upload.")
    sys.stdout.flush()

    success_count = 0
    error_count = 0
    validation_error_count = 0

    for idx, mef_file in enumerate(mef_files, 1):
        logging.info(f"[{idx}/{len(mef_files)}] Uploading MEF: {os.path.basename(mef_file)}")
        sys.stdout.flush()
        
        response = None
        try:
            with open(mef_file, 'rb') as f:
                mef_params = {
                    'metadataType': 'METADATA',
                    'uuidProcessing': PARAMETER_UUID_PROCESSING,
                    'rejectIfInvalid': PARAMETER_VALIDATION,
                    'assignToCatalog': ASSIGN_TO_CATALOG,
                    'transformWith': TRANSFORMATION_TO_ECH0271,
                    'changeDate': UPDATE_DATE_STAMP
                }
                
                if not ASSIGN_TO_CATALOG:
                    mef_params['group'] = PARAMETER_GROUP
                    logging.info(f"Using group {PARAMETER_GROUP} for MEF (assignToCatalog=False)")
                    sys.stdout.flush()
                else:
                    logging.info(f"Using group from MEF file (assignToCatalog=True)")
                    sys.stdout.flush()
                
                response = session.post(
                    f"{API_URL}/records",
                    files={'file': (os.path.basename(mef_file), f, 'application/zip')},
                    params=mef_params,
                    verify=False
                )
                response.raise_for_status()
                upload_response = response.json()

                # Check for errors first
                errors = upload_response.get("errors", [])
                if errors:
                    logging.error(f"❌ Import failed for {os.path.basename(mef_file)}")
                    for err in errors[:3]:  # Show first 3 errors
                        logging.error(f"   Error: {err.get('message', 'Unknown error')[:200]}")
                    sys.stdout.flush()
                    validation_error_count += 1
                    continue

                # Extract the real metadata UUID from metadataInfos OR metadata
                metadata_infos = upload_response.get("metadataInfos", {})
                metadata_list = upload_response.get("metadata", [])
                
                real_uuid = None
                
                # Try metadataInfos first (contains internal ID)
                if metadata_infos:
                    real_uuid = list(metadata_infos.keys())[0]
                    logging.info(f"✅ MEF imported successfully with internal ID: {real_uuid}")
                # Try metadata list (contains UUID)
                elif metadata_list:
                    real_uuid = metadata_list[0] if isinstance(metadata_list, list) else metadata_list
                    logging.info(f"✅ MEF imported successfully with UUID: {real_uuid}")
                # Check numberOfRecordsProcessed
                elif upload_response.get("numberOfRecordsProcessed", 0) > 0:
                    # Import succeeded but no UUID in response - use report UUID as fallback
                    report_uuid = upload_response.get("uuid")
                    logging.info(f"✅ MEF imported successfully (report ID: {report_uuid})")
                    logging.warning(f"⚠️  No metadata UUID found in response, skipping validation/publication/ownership")
                    success_count += 1
                    sys.stdout.flush()
                    continue
                else:
                    logging.warning(f"⚠️ No metadata info found for MEF {os.path.basename(mef_file)}")
                    logging.debug(f"Response: {json.dumps(upload_response, indent=2)}")
                    sys.stdout.flush()
                    error_count += 1
                    continue
                
                sys.stdout.flush()

                # Step 2: Validate MEF if PARAMETER_VALIDATION is True
                if PARAMETER_VALIDATION and real_uuid:
                    try:
                        validate_url = f"{API_URL}/records/validate"
                        validate_params = {'uuids': real_uuid}
                        v_resp = session.put(validate_url, params=validate_params, verify=False)
                        v_resp.raise_for_status()
                        logging.info(f"✅ Validation completed for {real_uuid}")
                        sys.stdout.flush()
                    except Exception as e:
                        logging.warning(f"⚠️ Validation failed for {real_uuid}: {e}")
                        sys.stdout.flush()

                # Step 3: Publish MEF if PARAMETER_PUBLICATION is True
                if PARAMETER_PUBLICATION and real_uuid:
                    try:
                        publish_url = f"{API_URL}/records/{real_uuid}/publish"
                        p_resp = session.put(publish_url, verify=False)
                        p_resp.raise_for_status()
                        logging.info(f"✅ Published {real_uuid}")
                        sys.stdout.flush()
                    except Exception as e:
                        logging.warning(f"⚠️ Publication failed for {real_uuid}: {e}")
                        sys.stdout.flush()

                success_count += 1

        except Exception as e:
            logging.error(f"❌ Error processing MEF {os.path.basename(mef_file)}: {e}")
            sys.stdout.flush()
            if response is not None:
                logging.error(f"Response content: {response.content[:500]}")
                sys.stdout.flush()
            error_count += 1

    # Summary
    logging.info("\n" + "="*60)
    logging.info("UPLOAD SUMMARY")
    logging.info("="*60)
    logging.info(f"Total MEF files: {len(mef_files)}")
    logging.info(f"✅ Successfully uploaded: {success_count}")
    logging.info(f"⚠️  Validation errors (rejected): {validation_error_count}")
    logging.info(f"❌ Other errors: {error_count}")
    logging.info("="*60)
    sys.stdout.flush()
    
    if validation_error_count > 0 and PARAMETER_VALIDATION:
        logging.warning("\n💡 TIP: Set PARAMETER_VALIDATION = False in config.py to import invalid MEF files")
        sys.stdout.flush()