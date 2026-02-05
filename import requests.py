import requests
import json
import config

DEV_API_URL = config.API_URLS['DEV']

# Authentification
session = requests.Session()
session.auth = (config.GEOCAT_USERNAME, config.PASSWORDS['DEV'])

# Charger les traductions à ajouter (sans les IDs)
with open('ui_translation_clean.json', 'r', encoding='utf-8') as f:
    translations = json.load(f)

# Retirer les IDs pour les nouvelles entrées
for item in translations:
    if 'id' in item:
        del item['id']
    if '$$hashKey' in item:
        del item['$$hashKey']

# Envoyer via POST sur /custom
response = session.post(
    f"{DEV_API_URL}/i18n/db/custom",
    json=translations,
    headers={'Content-Type': 'application/json'},
    verify=False
)

print(f"Status: {response.status_code}")
print(f"Response: {response.text}")

if response.status_code in [200, 201]:
    print(f"✅ {len(translations)} traductions ajoutées avec succès!")
else:
    print(f"❌ Erreur: {response.status_code}")
    print(response.text)