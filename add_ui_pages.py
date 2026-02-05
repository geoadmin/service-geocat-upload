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

if config.PROXY_HTTP or config.PROXY_HTTPS:
    session.proxies.update({
        "http": config.PROXY_HTTP or "",
        "https": config.PROXY_HTTPS or ""
    })

# 1. S'authentifier via /me
print("🔐 Authentification...")
me_response = session.get(
    f"{DEV_API_URL}/me",
    headers={"accept": "application/json"},  # ✅ Ajout du header accept
    timeout=30
)

if me_response.status_code != 200:
    print(f"❌ Échec d'authentification: {me_response.status_code}")
    print(f"Réponse: {me_response.text[:500]}")  # ✅ Afficher le détail de l'erreur
    exit(1)

xsrf_token = session.cookies.get("XSRF-TOKEN")
session.headers.update({
    "X-XSRF-TOKEN": xsrf_token,
    "Content-Type": "application/json",
    "accept": "application/json"
})

user_info = me_response.json()
print(f"✅ Connecté en tant que: {user_info.get('username')}")
print(f"🔑 Token XSRF: {xsrf_token[:20] if xsrf_token else 'N/A'}...\n")

# 2. Définir les pages à créer
pages = [
    {
        "language": "eng",
        "pageId": "documentation",
        "label": "Documentation",
        "link": "https://info.geocat.ch/en",
        "icon": "fa-book"
    },
    {
        "language": "ger",
        "pageId": "documentation",
        "label": "Dokumentation",
        "link": "https://info.geocat.ch/de",
        "icon": "fa-book"
    },
    {
        "language": "fre",
        "pageId": "documentation",
        "label": "Documentation",
        "link": "https://info.geocat.ch/fr",
        "icon": "fa-book"
    },
    {
        "language": "ita",
        "pageId": "documentation",
        "label": "Documentazione",
        "link": "https://info.geocat.ch/it",
        "icon": "fa-book"
    }
]

print("📄 Création des pages statiques...\n")

for page in pages:
    lang = page["language"]
    page_id = page["pageId"]
    
    # Étape 1 : Créer la page avec POST /api/pages/
    print(f"➤ [{lang}] Création de la page '{page_id}'...")
    
    create_response = session.post(
        f"{DEV_API_URL}/pages/",
        params={
            "language": lang,
            "pageId": page_id,
            "format": "LINK",
            "link": page["link"]
        },
        timeout=30
    )
    
    if create_response.status_code in [200, 201]:
        print(f"  ✅ Page créée")
    elif create_response.status_code == 409:
        print(f"  ⚠️  Page existe déjà, mise à jour...")
        # Mettre à jour la page existante
        update_response = session.put(
            f"{DEV_API_URL}/pages/{lang}/{page_id}",
            json={
                "format": "LINK",
                "link": page["link"],
                "label": page["label"],
                "icon": page["icon"],
                "status": "PUBLIC"
            },
            timeout=30
        )
        if update_response.status_code in [200, 204]:
            print(f"  ✅ Page mise à jour")
    else:
        print(f"  ❌ Erreur création: {create_response.status_code}")
        print(f"     {create_response.text[:200]}")
        continue
    
    # Étape 2 : Ajouter la page à la section TOP
    print(f"  ➤ Ajout à la section TOP...")
    section_response = session.post(
        f"{DEV_API_URL}/pages/{lang}/{page_id}/TOP",
        timeout=30
    )
    
    if section_response.status_code in [200, 201, 204]:
        print(f"  ✅ Ajoutée à TOP")
    else:
        print(f"  ❌ Erreur section: {section_response.status_code}")
        print(f"     {section_response.text[:200]}")
    
    # Étape 3 : Changer le statut en PUBLIC
    print(f"  ➤ Changement du statut en PUBLIC...")
    status_response = session.put(
        f"{DEV_API_URL}/pages/{lang}/{page_id}/PUBLIC",
        timeout=30
    )
    
    if status_response.status_code in [200, 204]:
        print(f"  ✅ Statut PUBLIC")
    else:
        print(f"  ⚠️  Erreur statut: {status_response.status_code}")
    
    print()

# 3. Vérifier que les pages ont été créées
print("\n📋 Vérification des pages créées...")
verify_response = session.get(f"{DEV_API_URL}/pages")

if verify_response.status_code == 200:
    all_pages = verify_response.json()
    doc_pages = [p for p in all_pages if p.get('pageId') == 'documentation']
    
    print(f"✓ {len(doc_pages)} pages 'documentation' trouvées:")
    for p in doc_pages:
        sections = p.get('sections', [])
        print(f"  - [{p['language']}] {p.get('label')} | sections: {sections} | status: {p.get('status')}")
else:
    print(f"❌ Impossible de vérifier: {verify_response.status_code}")

# 4. Mettre à jour la config UI pour ajouter "documentation" au topCustomMenu
print("\n📥 Mise à jour du topCustomMenu...")
ui_config_response = session.get(f"{DEV_API_URL}/site/settings/ui")

if ui_config_response.status_code == 200:
    ui_config = ui_config_response.json()
    
    if 'mods' not in ui_config:
        ui_config['mods'] = {}
    
    if 'header' not in ui_config['mods']:
        ui_config['mods']['header'] = {}
    
    if 'topCustomMenu' not in ui_config['mods']['header']:
        ui_config['mods']['header']['topCustomMenu'] = [
            "gn-site-name-menu",
            "gn-search-menu",
            "gn-map-menu",
            "gn-contribute-menu",
            "gn-admin-menu"
        ]
    
    # Ajouter "documentation" si pas déjà présent
    menu = ui_config['mods']['header']['topCustomMenu']
    if 'documentation' not in menu:
        # Insérer avant gn-admin-menu
        if 'gn-admin-menu' in menu:
            idx = menu.index('gn-admin-menu')
            menu.insert(idx, 'documentation')
        else:
            menu.append('documentation')
        
        # Sauvegarder
        save_response = session.put(
            f"{DEV_API_URL}/site/settings/ui",
            json=ui_config,
            timeout=60
        )
        
        if save_response.status_code in [200, 204]:
            print(f"✅ topCustomMenu mis à jour: {menu}")
        else:
            print(f"❌ Erreur mise à jour topCustomMenu: {save_response.status_code}")
    else:
        print(f"✓ 'documentation' déjà dans topCustomMenu")
else:
    print(f"❌ Impossible de récupérer la config UI: {ui_config_response.status_code}")

print("\n" + "="*60)
print("✅ TERMINÉ !")
print("="*60)
print("\n🔄 Rechargez GeoNetwork (Ctrl+F5)")
print("   Le lien 'Documentation' devrait apparaître dans le header TOP !")
print("\n👋 Fin du script")