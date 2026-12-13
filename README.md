<img src="jhr-bend.svg" width="72" alt="Poinçon, tôle et matrice">

# JHR Bend Simulator

**Vibe-codé avec Codex** · Windows · Python 3.13 · Qt et VTK

JHR Bend permet de visualiser comment présenter, tourner et déplacer une tôle entre deux postes de pliage. La presse démarre vide. Choisissez **Importer STEP** pour charger une pièce. L’application fonctionne sans logiciel de CAO et sans dossier client.

![Vue 3D et coupe synchronisée](media/atelier.png)

[Voir les cinq plis et les quatre reprises à vitesse double](media/cycle.mp4) · [Voir le retour élastique au ralenti](media/retour.mp4)

## Installation Windows x64

Pour la version compilée, lancer [l’installateur Windows x64 de la dernière version](https://github.com/JoLaFripouille/jhr-bend-simulator/releases/latest). Le programme s’installe pour le compte Windows courant. Python est intégré. Les machines et stocks sont conservés dans `%LOCALAPPDATA%\JHR\BendSimulator\atelier.json` et les temps dans les préférences Windows. Les données de la version source restent distinctes.

Au démarrage, la version Windows interroge les versions publiques du dépôt GitHub configuré dans `updates.py`. Seuls le numéro de version du logiciel et les informations habituelles d’une requête réseau sont transmis. Les pièces CAO et les stocks restent locaux. Un clic sur la version permet de vérifier manuellement. Après confirmation, l’application vérifie la taille et l’empreinte SHA-256 de l’installateur avant de le lancer. La mise à jour nécessite une connexion. La simulation fonctionne hors ligne.

## Premier essai depuis les sources

1. Installer Python 3.13 x64 avec le lanceur Windows. Extraire le projet dans un dossier accessible en écriture.
2. Double-cliquer sur **Lancer.cmd**. Le premier lancement télécharge les dépendances dans un environnement isolé sous `%LOCALAPPDATA%\JHR\PliageDemo`. Les lancements suivants fonctionnent hors ligne.
3. Cliquer sur **Importer STEP** et choisir une pièce compatible. Lancer la lecture avec **Espace**. Les points colorés de la barre de lecture permettent de rejoindre chaque pli après relâchement.
4. Mettre en pause et passer à **V16** pour comparer la coupe au même instant. Cliquer sur **Matière et temps** pour modifier les hypothèses de chiffrage.

| Perte d’appui | Retour élastique simulé |
|---|---|
| ![Alerte de bord court](media/appui.png) | ![Angle sous charge et cible en traits d’axe](media/retour.png) |

Les séparateurs sont réglables. En vue automatique, le panneau passe en bas en portrait et à droite en paysage. La liste de presses utilise les fiches locales de **Machines et stocks**. Le choix de la presse actualise le contrôle de longueur, les stocks et les temps. La géométrie de la presse reste celle de la démonstration.

## Import CAO

Utiliser **Importer STEP** ou déposer un fichier sur le lanceur. Exporter une pièce pliée en un seul solide valide, en conservant les surfaces cylindriques. Le lecteur Open CASCADE travaille sur la géométrie, indépendamment du logiciel d’origine (SolidWorks, FreeCAD, Fusion ou autre). Les tests inclus utilisent des STEP générés par OCCT. Ils ne couvrent pas chaque exporteur.

| Entrée | Fonction disponible |
|---|---|
| Bac STEP reconnu avec quatre côtés relevés et un retour rentrant, épaisseur 3 mm, rayon intérieur 4 mm, compatible avec les postes fixes | Cinq plis à 90°, deux postes fixes, transferts, coupes et butées |
| U avec deux plis parallèles à 90° reconnus | Simulation dédiée et choix de l’ordre des plis |
| Autre solide STEP ou STP valide | Consultation 3D si le maillage est possible |
| SAT, fichiers de CAO natifs | Conversion préalable en STEP nécessaire |

## Interpréter la simulation

Le mouvement est géométrique. Les angles, les trajectoires et les appuis sont idéalisés. Le retour élastique automatique prend la borne haute des estimations à 90°, avec 2° par défaut. Les 6° du 5083 H111 proviennent d’un exemple à 2 mm. Leur emploi à 3 mm illustre le surpliage. Le développé de démonstration utilise un facteur K modifiable. Le compteur de lecture est distinct du temps de production estimé.

**Aucune validation machine.** Les contacts, efforts, dégagements et corrections angulaires sont à confirmer pour la pièce, le matériau, la machine et les outils réels. Aucun programme de commande numérique n’est produit.

## Développement

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m unittest discover
.venv\Scripts\python.exe jhr_bend.py
```

Le point d’entrée est `jhr_bend.py`. Le bac synthétique est défini dans `m01.py`, les transferts dans `handling.py`, les coupes dans `sections_m01.py` et la lecture STEP dans `step_import.py`. Les tables personnelles, fichiers CAO et stocks restent locaux. Avant tout partage, contrôler le contenu des fichiers suivis.

## Construire une version Windows

Installer Inno Setup 6 avec le français et, dans l’environnement Python du projet, `pyinstaller==6.22.3` et `pillow`. Vérifier le propriétaire et le nom du dépôt dans `updates.py`. Modifier `VERSION` puis lancer `./windows/build.ps1 -Python .venv/Scripts/python.exe`. Le résultat se trouve dans `%LOCALAPPDATA%\JHR\BendBuild`.

Pour rendre une mise à jour détectable, publier une version stable GitHub avec le tag `vX.Y.Z` et joindre `JHR-Bend-Setup-X.Y.Z-x64.exe`. Conserver l’identifiant Inno Setup. Un push seul, un brouillon ou une préversion ne déclenche aucune proposition. Le contrôle utilise l’empreinte fournie par GitHub et ne remplace pas une signature Authenticode.

## Licence et références

Code original et icône sous [licence MIT](LICENSE), © 2026 JHR. Projet indépendant. Les marques, catalogues, données de tiers et dépendances restent soumis à leurs conditions respectives.

### Sources LVD

- **[Tooling Essentials](https://www.lvdgroup.com/sites/default/files/uploads/downloads/tooling_essentials_en_nl_fr_de_1.cleaned.pdf)** — [efforts et matières, p. 34–35](https://www.lvdgroup.com/sites/default/files/uploads/downloads/tooling_essentials_en_nl_fr_de_1.cleaned.pdf#page=34), [matrices, p. 38](https://www.lvdgroup.com/sites/default/files/uploads/downloads/tooling_essentials_en_nl_fr_de_1.cleaned.pdf#page=38), [serrages, p. 52](https://www.lvdgroup.com/sites/default/files/uploads/downloads/tooling_essentials_en_nl_fr_de_1.cleaned.pdf#page=52) et [profils de poinçons, p. 54–78](https://www.lvdgroup.com/sites/default/files/uploads/downloads/tooling_essentials_en_nl_fr_de_1.cleaned.pdf#page=54). Le champ `page` de chaque profil dans `LVD.json` renvoie à sa fiche.
- **[Easy-Form](https://www.lvdgroup.com/sites/default/files/uploads/downloads/easy-form-2023_en.pdf)** — [butées arrière et doigts, p. 6](https://www.lvdgroup.com/sites/default/files/uploads/downloads/easy-form-2023_en.pdf#page=6). Le dessin a servi de référence pour `Doigt-LVD.json`.

### Retour élastique

- [Koventor](https://koventor.fr/blog/retour-elastique-pliage-tole), [Ganesh Multitech](https://www.ganeshmultitech.com/blog/aluminium-sheet-metal-bending-guidelines), [CNDY Press](https://www.cndypress.com/stainless-steel-vs-carbon-steel-bending-does-your-press-brake-need-different-settings.html) et [WILA](https://www.wilatooling.com/tooladvisor/bending-information/) pour les hypothèses de retour élastique.
