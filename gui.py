import PySimpleGUI as sg
import subprocess

def save_and_run(values):
    try:
        # Récupérer les valeurs des champs
        geocat_username = values['GEOCAT_USERNAME']
        geocat_password = values['GEOCAT_PASSWORD']
        path_to_xml = values['PATH_TO_XML_FILES']
        api_url = values['API_URL']

        # Écrire les valeurs dans config.py
        with open("config.py", "r") as file:
            lines = file.readlines()

        with open("config.py", "w") as file:
            for line in lines:
                if line.startswith("GEOCAT_USERNAME"):
                    file.write(f"GEOCAT_USERNAME = '{geocat_username}'\n")
                elif line.startswith("GEOCAT_PASSWORD"):
                    file.write(f"GEOCAT_PASSWORD = '{geocat_password}'\n")
                elif line.startswith("PATH_TO_XML_FILES"):
                    file.write(f"PATH_TO_XML_FILES = r'{path_to_xml}'\n")
                elif line.startswith("API_URL"):
                    file.write(f"API_URL = '{api_url}'\n")
                else:
                    file.write(line)

        # Exécuter main.py
        subprocess.run(["python", "main.py"], check=True)
        sg.popup("Succès", "Le script a été exécuté avec succès.")
    except Exception as e:
        sg.popup_error("Erreur", f"Une erreur s'est produite : {e}")

# Définir la mise en page de la fenêtre
layout = [
    [sg.Text("GEOCAT_USERNAME:"), sg.Input(key='GEOCAT_USERNAME')],
    [sg.Text("GEOCAT_PASSWORD:"), sg.Input(key='GEOCAT_PASSWORD', password_char='*')],
    [sg.Text("PATH_TO_XML_FILES:"), sg.Input(key='PATH_TO_XML_FILES')],
    [sg.Text("API_URL:"), sg.Input(key='API_URL')],
    [sg.Button("Sauvegarder et Exécuter"), sg.Button("Quitter")]
]

# Créer la fenêtre
window = sg.Window("Configuration et Exécution", layout)

# Boucle d'événements
while True:
    event, values = window.read()
    if event == sg.WINDOW_CLOSED or event == "Quitter":
        break
    if event == "Sauvegarder et Exécuter":
        save_and_run(values)

window.close()
