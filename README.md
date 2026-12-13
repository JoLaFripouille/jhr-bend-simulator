<img src="jhr-bend.svg" width="72" alt="Poinçon, tôle et matrice">

# JHR Bend Simulator

**Vibe-codé avec Codex** · Windows · Python 3.13 · Qt et VTK · [Version Android et APK](https://github.com/JoLaFripouille/jhr-bend-android)

**Créez une tôle, simulez son pliage et préparez les fichiers pour l’atelier.** Vous pouvez aussi partir d’un fichier STEP.

| Modéliser la tôle | Simuler le pliage | Préparer l’atelier |
|---|---|---|
| [![Vue de dessus, coupe cotée et aperçu 3D du bac](media/modelisation.png)](media/modelisation.png) | [![Presse en 3D et coupe synchronisée](media/atelier.png)](media/atelier.png) | [![Plan A3 du bac avec développé et tableau des plis](media/plan-bac.png)](media/plan-bac.pdf) |
| Tracez les plis et placez les perçages en 2D. La pièce se met à jour en 3D. | Suivez les plis sur la presse, les reprises et les collisions détectées. | Générez le plan de pliage en PDF et le développé en DXF. |
| [Agrandir l’éditeur](media/modelisation.png) | [Voir le cycle de pliage](media/cycle.mp4) | [Plan PDF](media/plan-bac.pdf) · [Développé DXF](media/bac-ex01.dxf) |

## Exemples de plans de pliage A3

Le bac **EX-01** présenté dans l’éditeur comporte quatre plis et quatre perçages. Le [profil en Z EX-02 (PDF)](media/plan-profil.pdf) montre deux plis opposés. Les numéros du développé renvoient au tableau des plis.

[Voir le retour élastique au ralenti](media/retour.mp4)

Dans **Créer tôle → Export → PDF**, réglez les échelles et déplacez les vues et le tableau avant l’export. Un double-clic sur un titre permet de le déplacer indépendamment. Pour un bac STEP compatible, ouvrez **Modifier · Plan PDF** depuis la simulation.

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

## Profils personnalisés

Dans **⚙ Paramètres → Ajouter un outil**, importer une coupe DXF plane XY, sans cotation, ou ouvrir l’exemple multi-V fictif. La première sélection place la cible, la seconde indique le côté d’arrivée du couteau. Les accrochages visent les sommets, les milieux, les centres et le contour. Alt permet une saisie libre. La molette zoome et le bouton central déplace la vue. Les coordonnées sont en millimètres. Pour un DXF sans unité, vérifier l’échelle.

Chaque fiche conserve la marque, le type, la longueur, les tracés, les axes et l’axe actif dans `%LOCALAPPDATA%/JHR/BendSimulator/profils.json`. Les fiches sont accessibles dans Paramètres et les références dans Machines et stocks. Les axes personnalisés restent dans l’éditeur 2D et ne pilotent pas la simulation 3D.

## U ouverts

Le calcul propose un poste commun aux deux plis, sans obstacle aux bouts, pour la vue U en V12. Il minimise le nombre de segments puis le dépassement dans la longueur de la presse. Les zones A et B de la vue représentent deux parties réglables du même poste. La forme de l’outil reste générique.

## Montage automatique des bacs compatibles

À l’import, le calcul cherche deux postes fixes avec les mêmes longueurs de segments en haut et en bas. **Montage auto** relance le calcul. Survoler le résumé sous ce bouton pour voir les segments. Les intervalles orange correspondent aux manipulations, les bleus aux cycles de presse.

La recherche compare six ordres, bouts en premier et retour avant son côté porteur. Elle privilégie les séquences avec le moins de rotations. Un passage entre postes ne change aucun outil. Dans **Matière et temps**, les changements supplémentaires se comptent pour la série entière, hors réglage initial et hors temps déjà chronométré.

Avec un stock vide, les longueurs du catalogue servent à proposer un montage théorique. Un stock renseigné limite le calcul aux segments disponibles après réservations. Les hypothèses de cette version incluent une ligne de 3 m au maximum, un intervalle minimal de 100 mm, un écart de longueur de −6 à +1 mm par rapport au pli le plus court du poste et des entraxes de doigts fixes. Vérifier les extrémités de pli. Le contrôle échantillonne les arêtes de la pièce contre les outils à 0°, 30°, 60°, 90° et au surpliage. Il ne valide ni les trajectoires de transfert ni la faisabilité en atelier.

## Rayons et mise à plat

Le STEP d’origine reste intact. Pour les nuances documentées, les rayons en pliage en l’air sont estimés à partir des [coefficients par nuance](https://calcoi.com/en/calculator/press-brake-tonnage-calculator/) avec le rayon du nez comme borne indicative. Le rayon réel dépend du montage. Les cotes extérieures nominales sont conservées.

La table atelier optionnelle `%LOCALAPPDATA%/JHR/BendSimulator/FlattenPlate.json` suit le format [Dev FlattenPlate](https://github.com/JoLaFripouille/Dev_FlattenPlate). À 90°, la déduction par famille, épaisseur et V est prioritaire pour la mise à plat. Le poinçon de référence est affiché pour comparaison. Le facteur K est équivalent pour cette géométrie uniquement. En l’absence de correspondance, contrôler l’hypothèse affichée. Les données atelier ne sont pas incluses dans l’installateur.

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
