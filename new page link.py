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

# 1. S'authentifier via /me
print("🔐 Authentification...")
me_response = session.get(
    f"{DEV_API_URL}/me",
    headers={"accept": "application/json"},
    timeout=30
)

if me_response.status_code != 200:
    print(f"❌ Échec d'authentification: {me_response.status_code}")
    exit(1)

# Récupérer le token XSRF
xsrf_token = session.cookies.get("XSRF-TOKEN")
session.headers.update({
    "X-XSRF-TOKEN": xsrf_token,
    "Content-Type": "application/json",
    "accept": "application/json"
})

print(f"✅ Connecté en tant que: {me_response.json().get('username')}")

# 2. Définir la nouvelle page
page_data = {
    "language": "fre",
    "pageId": "doc-fr",  # ID unique pour votre page
    "format": "LINK",
    "link": "https://info.geocat.ch/fr",  # Votre lien
    "content": "",
    "status": "PUBLIC",  # ou "HIDDEN" si vous voulez qu'elle soit cachée
    "groups": None,
    "label": "Documentation",  # Le label qui apparaîtra dans le menu
    "sections": ["TOP"],  # Où placer le lien (TOP, FOOTER, etc.)
    "icon": "fa-book"  # Icône FontAwesome
}

# 3. Créer la page via POST
print("\n📤 Création de la page...")
response = session.post(
    f"{DEV_API_URL}/pages",
    json=page_data,
    timeout=30
)

print(f"\n📊 Status: {response.status_code}")

if response.status_code in [200, 201]:
    print(f"✅ Page créée avec succès!")
    try:
        result = response.json()
        print(f"Résultat: {json.dumps(result, indent=2)}")
    except:
        print(f"Réponse: {response.text}")
    
    # Vérifier
    verify_response = session.get(f"{DEV_API_URL}/pages")
    if verify_response.status_code == 200:
        pages = verify_response.json()
        print(f"\n✓ Total de pages: {len(pages)}")
        
        # Trouver notre page
        our_page = next((p for p in pages if p.get('pageId') == 'static-map'), None)
        if our_page:
            print(f"✓ Page trouvée: {our_page.get('label')}")
else:
    print(f"❌ Erreur: {response.status_code}")
    print(f"Réponse: {response.text[:500]}")

print("\n👋 Terminé")