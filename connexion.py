"""À lancer UNE FOIS : python connexion.py

Ouvre un navigateur : connectez-vous vous-même sur le site (identifiants saisis
dans la page, jamais dans le code), puis revenez au terminal et appuyez sur
Entrée. La session est enregistrée dans session.json et réutilisée par
collecte.py. Ne partagez pas ce fichier : il donne accès à votre compte.
"""
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    navigateur = p.chromium.launch(headless=False)
    page = navigateur.new_context().new_page()
    page.goto("https://dagbok.olympiatoppen.no")
    input("Connectez-vous dans la fenêtre, puis appuyez sur Entrée ici... ")
    page.context.storage_state(path="session.json")
    navigateur.close()
print("Session enregistrée dans session.json")
