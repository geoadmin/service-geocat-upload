import requests
import json
import config
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DEV_API_URL = config.API_URLS['DEV']

# Créer une session avec authentification
session = requests.Session()
session.auth = (config.GEOCAT_USERNAME, config.PASSWORDS['DEV'])
session.verify = False

# Ajouter les proxies si configurés
if config.PROXY_HTTP or config.PROXY_HTTPS:
    session.proxies.update({
        "http": config.PROXY_HTTP or "",
        "https": config.PROXY_HTTPS or ""
    })

# 1. S'authentifier via /me pour obtenir le token XSRF
print("🔐 Authentification...")
me_response = session.get(
    f"{DEV_API_URL}/me",
    headers={"accept": "application/json"},
    timeout=30
)

if me_response.status_code != 200:
    print(f"❌ Échec d'authentification: {me_response.status_code}")
    print(me_response.text)
    exit(1)

# Récupérer le token XSRF
xsrf_token = session.cookies.get("XSRF-TOKEN")
session.headers.update({
    "X-XSRF-TOKEN": xsrf_token,
    "accept": "application/json"
})

user_info = me_response.json()
print(f"✅ Connecté en tant que: {user_info.get('username', 'N/A')}")
print(f"🔑 Token XSRF: {xsrf_token[:20]}...")

# 2. Charger les traductions
print("\n📂 Chargement des traductions...")
with open('ui_translation_clean.json', 'r', encoding='utf-8') as f:
    translations = json.load(f)

print(f"📊 {len(translations)} traductions à ajouter")

# 3. Récupérer les traductions existantes
print("\n📋 Récupération des traductions existantes...")
get_response = session.get(f"{DEV_API_URL}/i18n/db/translations")

if get_response.status_code == 200:
    existing = get_response.json()
    print(f"✓ {len(existing)} traductions existantes trouvées")
    
    # Trouver l'ID maximum
    max_id = max([t['id'] for t in existing], default=0)
    print(f"🔢 ID maximum actuel: {max_id}")
    
    # Assigner des nouveaux IDs à partir de max(610, max_id + 1)
    next_id = max(610, max_id + 1)
    for i, item in enumerate(translations):
        item['id'] = next_id + i
        # Retirer $$hashKey s'il existe
        item.pop('$$hashKey', None)
    
    print(f"🆕 Nouveaux IDs assignés: {next_id} à {next_id + len(translations) - 1}")
else:
    print(f"⚠️  Impossible de récupérer les traductions: {get_response.status_code}")
    exit(1)

# 4. Envoyer les traductions via PUT
print(f"\n📤 Envoi des traductions...")
response = session.put(
    f"{DEV_API_URL}/i18n/db/translations",
    json=translations,
    headers={"Content-Type": "application/json"},
    timeout=60
)

print(f"\n📊 Status: {response.status_code}")
print(f"Response: {response.text[:500] if response.text else '(vide)'}")

if response.status_code in [200, 201, 204]:
    print(f"\n✅ {len(translations)} traductions ajoutées avec succès!")
    
    # Vérifier
    verify_response = session.get(f"{DEV_API_URL}/i18n/db/translations")
    if verify_response.status_code == 200:
        new_count = len(verify_response.json())
        print(f"✓ Vérification: {new_count} traductions au total maintenant")
        print(f"✓ {new_count - len(existing)} nouvelles traductions ajoutées")
elif response.status_code == 403:
    print("\n❌ 403 Forbidden")
    print("Vérifiez que votre utilisateur a les droits Administrator/UserAdmin")
else:
    print(f"\n❌ Erreur: {response.status_code}")
    try:
        error_detail = response.json()
        print(f"Détails: {error_detail}")
    except:
        print(f"Réponse brute: {response.text[:1000]}")

print("\n👋 Terminé")