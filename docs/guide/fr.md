document_title: Oudex Flow – Guide de l’utilisateur
running_head: Oudex Flow – Guide de l’utilisateur
running_foot: Version {version}
contents: Sommaire
chapter: Chapitre
figure: Figure
see: chapitre {number}, « {title} », page {page}
note: Remarque
important: Important
caution: Attention
tip: Conseil
cover_kind: Documentation produit
cover_title: Guide de l’utilisateur
cover_subtitle: Dossiers techniques, décisions, commandes et conteneurs, du premier envoi à la livraison sur site
cover_product: Produit
cover_product_value: Oudex Flow pour Windows, version {version}
cover_edition: Édition
cover_edition_value: Décembre 2026, français
cover_reader: Public
cover_reader_value: Équipes projet, achats et logistique ; responsable de l’ordinateur
cover_system: Système
cover_system_value: Windows 10 version 1809 ou ultérieure, 64 bits
cover_licence: Licence
cover_licence_value: Logiciel libre, GNU General Public License version 3
---
# {#about} À propos de ce guide

Oudex Flow suit chaque article d’un projet : son dossier technique, la décision du vérificateur, la commande, puis les conteneurs jusqu’au site. Ce guide explique son utilisation dans l’ordre du travail.

## Comment avance un article

@flow [[status_non_submitted]] | [[status_in_progress]] | [[status_not_ordered]] | [[status_ordered]] | [[status_in_transit]] | [[status_delivered]]

| État | Ce qui s’est passé | Ce qu’il faut faire |
| [[status_non_submitted]] | L’article est seulement dans le catalogue | Envoyer son dossier technique : {ref:files} |
| [[status_in_progress]] | Le dossier est envoyé, sans réponse | Saisir la décision quand elle arrive |
| [[status_rejected]] | Le vérificateur a refusé le dossier | Envoyer une nouvelle révision |
| [[status_not_ordered]] | Le dossier est approuvé | Saisir la date de la commande |
| [[status_ordered]] | La commande est passée | Saisir les conteneurs : {ref:shipping} |
| [[status_in_transit]] | Au moins un conteneur n’est pas encore sur site | Compléter les dates d’arrivée |
| [[status_delivered]] | Tous les conteneurs sont arrivés sur site | Rien |

## Conventions

| Notation | Signification |
| [[validate_send]] | Un bouton, un champ ou un onglet, écrit comme à l’écran |
| `Backups` | Un fichier, un dossier ou une valeur à saisir |
| Numéro dans un cercle ambre | Un repère sur une figure, expliqué sous celle-ci |

# {#start} Premiers pas

## Installer le programme

1. Lancez l’installateur et suivez les étapes. Windows peut demander l’autorisation d’un administrateur.
2. Ouvrez **Oudex Flow** depuis le menu Démarrer.
3. Cliquez sur le bouton au globe (`AR`, `FR` ou `EN`) et choisissez l’arabe, le français ou l’anglais. Le programme retient ce choix.

Une nouvelle version s’installe par-dessus l’ancienne : les données restent en place.

## La fenêtre principale

![main] La fenêtre principale
(1) Enregistrement, exports, mises à jour, dossier des données, ce guide et la langue
(2) Les documents du dossier sélectionné. Cliquez sur un type pour l’ouvrir
(3) Les chiffres du projet. Cliquez sur une carte pour ouvrir sa liste
(4) Envoyer un dossier, ou ajouter un article au catalogue
(5) Ce que vous pouvez faire de la ligne sélectionnée
(6) Recherche dans tous les onglets à la fois
(7) Un onglet par état, avec son nombre de lignes

> tip: Cliquez sur une remarque, un motif ou des réserves pour lire tout le texte dans une fenêtre. Son bouton [[edit]] ouvre l’endroit où le modifier.

> tip: Les boutons (5) sont aussi dans le menu du clic droit. Un double-clic sur une ligne ouvre la fenêtre la plus utile pour son état.

## Plusieurs projets

Le nom du projet en cours est à côté du titre Oudex Flow, en haut de la fenêtre. Chaque projet a ses articles, ses dossiers, ses conteneurs et ses sauvegardes : ce que vous faites dans l’un ne change rien aux autres.

1. Cliquez sur ce nom, puis sur [[project_new]].
2. La première fois, nommez le projet qui contient vos données actuelles, par exemple NORD.
3. Donnez le nom du nouveau projet, par exemple SUD. Il s’ouvre, vide.
4. Pour revenir, cliquez sur le nom et choisissez l’autre projet.

> important: Regardez le nom du projet avant de restaurer une sauvegarde ou de vider la base : seul ce projet est remplacé.

## Délai de réponse

Dans [[tab_in_progress]], [[waiting_days]] passe à l’orange, puis au rouge quand une réponse tarde trop. La limite est de 30 jours. Pour utiliser celle de votre contrat, ouvrez le menu [[settings]], [[answer_days]]. Chaque projet a la sienne.

## Couleurs de l'interface

Ouvrez le menu [[settings]], [[palette]], et choisissez. Le changement est immédiat, et votre saisie en cours reste. [[palette_morning]] est le jeu clair. Les fichiers Excel et Word gardent leurs couleurs.

## Taille d'affichage

Sur un petit écran, ouvrez le menu [[settings]], [[display_size]], et choisissez un pourcentage. [[display_automatic]] le fait tout seul.

# {#catalog} Le catalogue des articles

Un article doit être dans le catalogue avant l’envoi de son dossier.

![catalog] Le panneau du catalogue
(1) Importer toute une liste depuis Excel
(2) Code et désignation d’un article
(3) Ajouter cet article

### Ajouter un article

1. Cliquez sur [[ref_catalog_mode]].
2. Saisissez le code et la désignation.
3. Cliquez sur [[add_to_ref]].

L’article apparaît dans [[tab_not_submitted]]. Un même code ne peut pas servir deux fois, même avec d’autres majuscules.

### Importer une liste depuis Excel

1. Préparez un classeur. Seule sa première feuille est lue, avec un article par ligne, dans les colonnes ci-dessous.
2. Cliquez sur [[ref_catalog_mode]], puis sur [[import_excel]], et choisissez le classeur.

| Colonne | Contenu | Obligatoire |
| A | Code article | Oui |
| B | Désignation | Oui |
| C | Code FN. S’il est donné, un dossier technique est créé, envoyé ce jour | Non |

Les articles déjà présents au catalogue ne changent pas. Si le classeur est illisible, rien n’est ajouté.

# {#files} Les dossiers techniques

## Envoyer un dossier

![submit] Le panneau d’un nouveau dossier
(1) L’article, parmi ceux qui peuvent être envoyés
(2) Code FN, désignation et révision
(3) Date et référence de l’envoi
(4) Enregistrer le dossier

1. Cliquez sur [[new_fiche_mode]] et choisissez l’article.
2. Vérifiez le code FN, la révision et la date, et saisissez la référence du bordereau.
3. Cliquez sur [[validate_send]].

Le dossier apparaît dans [[tab_in_progress]], où [[waiting_days]] compte les jours depuis l’envoi.

## Saisir la décision

![decision] La décision sur un dossier
(1) La révision examinée
(2) La décision
(3) Date et référence de la réponse
(4) Date de la commande, ou [[not_yet]]

1. Sélectionnez le dossier et cliquez sur [[process]].
2. Choisissez la décision. Les champs nécessaires apparaissent.
3. Remplissez-les et cliquez sur OK.

| Décision | Effet |
| [[decision_approved_a]] | Le dossier passe dans [[tab_not_ordered]], ou dans [[tab_ordered]] si une date de commande est donnée |
| [[decision_approved_b]] | Même effet, et le dossier reste dans [[tab_reservations]] jusqu’à la levée de ses réserves |
| [[decision_rejected_c]] | Le dossier passe dans [[tab_rejected]]. Le motif est obligatoire |

> note: Un dossier qui a déjà des conteneurs ne peut pas être rejeté. Supprimez d’abord ses conteneurs.

## Suivre les réserves

Pour [[decision_approved_b]], écrivez ce que demande le vérificateur dans [[reservations]]. Le dossier apparaît alors dans [[tab_reservations]], même s’il est commandé ou livré. Quand le vérificateur accepte votre réponse, double-cliquez sur le dossier, remplissez [[reservations_lifted]] et cliquez sur OK.

## Renvoyer un dossier rejeté

1. Dans [[tab_rejected]], sélectionnez le dossier et cliquez sur [[process]]. La révision suivante est déjà choisie.
2. Gardez la décision [[decision_in_progress]], puis saisissez la nouvelle date et la nouvelle référence.
3. Cliquez sur OK.

Un nouveau dossier est créé pour la nouvelle révision. Le dossier rejeté reste dans [[tab_submitted]] et ne compte plus parmi les rejetés.

## Saisir la commande

1. Dans [[tab_not_ordered]], sélectionnez le dossier et cliquez sur [[order_action]].
2. Décochez [[not_yet]], choisissez la date et cliquez sur OK.

Le dossier passe dans [[tab_ordered]]. Pour annuler une commande saisie par erreur, cochez de nouveau [[not_yet]].

## Joindre les documents

![attachments] Les documents d’un dossier
(1) Type du document à ajouter
(2) Choisir les fichiers. Vous pouvez aussi les déposer dans la fenêtre
(3) Les documents du dossier, et ceux des autres révisions de l’article
(4) Ouvrir, copier, corriger le type ou supprimer

1. Sélectionnez le dossier et cliquez sur [[attachments]].
2. Choisissez le type : [[attachment_kind_sheet]], [[attachment_kind_sent_note]], [[attachment_kind_answer]], [[attachment_kind_return_note]] ou [[attachment_kind_other]].
3. Cliquez sur [[attachment_add]].

Quand un dossier est sélectionné, la barre d’outils nomme les types de documents qu’il a. Un clic sur un type ouvre le document, ou cette fenêtre s’il y en a plusieurs.

> tip: Joignez un bordereau une seule fois : il est affiché dans tous les dossiers qui portent le même numéro.

> note: Les fichiers s’ouvrent en lecture seule. Pour remplacer un document, ajoutez le nouveau et supprimez l’ancien. Les programmes (`.exe`) sont refusés, et un fichier ne peut pas dépasser 200 Mo.

## Corriger ou supprimer

[[edit]] ouvre tout ce qui a été saisi sur l’article et son dossier : codes, désignations, remarques, révision, dates, bordereaux, décision, motif, réserves et commande. Dans [[tab_all_articles]], il s’agit de la dernière soumission. Un changement du code article s’applique au catalogue et à tous ses dossiers.

- Une ligne de l’historique : sélectionnez le dossier, cliquez sur [[process]], choisissez la ligne, puis [[edit_history_entry]].
- Un conteneur : cliquez sur [[logistics]], choisissez-le, corrigez-le, puis [[update_shipment]].

> note: Ces corrections n’ajoutent aucune ligne à l’historique. Pour une vraie réponse ou une nouvelle révision, utilisez [[process]].

[[delete]] retire les lignes sélectionnées, après confirmation. Un article est supprimé avec ses dossiers, leur historique et leurs conteneurs. Une sauvegarde est faite avant : {ref:data}.

# {#shipping} Les conteneurs

## Saisir un conteneur

![containers] Les conteneurs d’un dossier
(1) Les conteneurs déjà saisis
(2) Numéro du conteneur et transporteur
(3) Les quatre dates. Cochez [[na]] tant qu’une date est inconnue
(4) Préparer une nouvelle saisie, supprimer, ou modifier le conteneur sélectionné
(5) Ajouter le conteneur

1. Sélectionnez un dossier commandé et cliquez sur [[logistics]].
2. Saisissez le numéro, choisissez le transporteur et donnez les dates connues.
3. Cliquez sur [[save_shipment]].

Pour compléter une date plus tard, cliquez sur le conteneur dans la liste, modifiez le formulaire, puis cliquez sur [[update_shipment]].

> important: [[save_shipment]] ajoute toujours un conteneur. Pour en modifier un, utilisez [[update_shipment]].

Quand un même conteneur transporte plusieurs dossiers, saisissez-le dans chacun. La colonne [[shared_with]] nomme les autres.

## Suivre les arrivées

![transit] Un conteneur est en retard
(1) Le nombre de dossiers en route
(2) [[eta]] et [[days_late]] sont en rouge quand un conteneur est en retard. [[arrived_count]] indique combien de conteneurs du dossier sont arrivés, par exemple 1/2
(3) Ce qui demande votre attention, toujours visible

Un conteneur est en retard quand son [[eta]] est dépassée et qu’il n’a de date d’arrivée ni au port ni sur site. Le dossier passe dans [[tab_delivered]] quand **tous** ses conteneurs ont une date d’arrivée sur site.

Double-cliquez sur un conteneur dans sa liste pour copier son numéro et ouvrir la page de suivi du transporteur, puis collez-y le numéro.

# {#find} Rechercher et exporter

## Rechercher et trier

- Saisissez du texte dans la recherche (`Ctrl+F`). Plusieurs mots sont possibles, dans n’importe quel ordre, avec ou sans accents. La recherche porte sur les codes, les désignations et les numéros de conteneur.
- Cliquez sur le titre d’une colonne pour trier. Un deuxième clic inverse l’ordre, un troisième rétablit l’ordre d’origine.

## Rapports Excel et Word

Cliquez sur [[export_docs]], choisissez [[export_excel]] ou [[export_word]], et choisissez l’emplacement. Le rapport a une partie par état, dans la langue de l’interface, et contient toutes les données : la recherche ne le limite pas.

> note: Si le rapport est ouvert dans Excel ou Word, fermez-le avant de l’écrire de nouveau sous le même nom.

# {#data} Données, sauvegardes et mises à jour

## Où sont les données

Toutes les données sont sur cet ordinateur, dans `%APPDATA%\OudexDossierFlow` : une base pour le projet, et une autre, `Oudex_Flow_Attachments.db`, pour ses pièces jointes. [[open_data_short]] ouvre ce dossier. Chaque saisie est enregistrée aussitôt : [[save]] n’est qu’une précaution de plus.

## Sauvegardes

| Sauvegarde | Quand | Conservées |
| Quotidienne | Au premier démarrage du jour | Les 30 dernières |
| De sécurité | Avant une suppression, une restauration ou une réinitialisation | Les 50 dernières de chaque sorte |
| Avant une mise à jour de la base | Avant que la nouvelle base remplace la vôtre | Toutes |
| La vôtre | Menu [[settings]], [[backup_db]] | À l’endroit choisi |

Les sauvegardes automatiques sont dans le dossier `Backups`, à l’intérieur du dossier des données.

> important: Ces sauvegardes sont sur le même disque que les données. De temps en temps, gardez une copie sur un autre disque.

> caution: Ces sauvegardes ne contiennent pas les pièces jointes. Pour en garder une copie, ouvrez le menu [[settings]] et cliquez sur [[attachments_export]]. [[attachments_import]] les remet en place, sans retirer celles qui y sont déjà.

### Restaurer une sauvegarde

1. Ouvrez le menu [[settings]] et cliquez sur [[restore_db]].
2. Choisissez le fichier et confirmez.

Les données actuelles sont d’abord sauvegardées. Un fichier qui n’est pas une base Oudex Flow est refusé, et rien ne change.

> caution: [[reset_data]] vide toute la base. Une sauvegarde est faite juste avant.

## Mises à jour

![update] La fenêtre des mises à jour
(1) Chercher les mises à jour maintenant
(2) Installer le nouveau programme
(3) Remplacer la base par celle qui est publiée
(4) Ajouter les pièces jointes publiées

Le programme cherche les mises à jour à son démarrage, et affiche cette fenêtre s’il en trouve une.

1. Cliquez sur [[drive_apply_program_update]]. L’installateur est téléchargé et vérifié, puis le programme se ferme.
2. Suivez l’installateur, puis rouvrez Oudex Flow.

> caution: [[drive_apply_database_update]] remplace **toutes** vos données par la base publiée par votre organisation. Ce que vous avez saisi depuis n’est alors plus que dans la sauvegarde faite juste avant.

[[drive_apply_files_update]] ajoute les pièces jointes publiées, dans un fichier à part. Celles que vous avez ajoutées sur cet ordinateur restent.

## Suivi de l’appareil

Dans la version préparée pour une organisation, le programme peut envoyer le nom de l’ordinateur, le nom d’utilisateur Windows, les versions du système, du programme et de la base, et les moments où il est ouvert, fermé ou mis à jour. Il n’envoie jamais vos articles ni vos dossiers. Le menu [[settings]] active ou désactive ce suivi. La version publique n’envoie rien.

# {#trouble} Raccourcis et problèmes

## Clavier

| Touches | Action |
| `F1` | Ouvrir ce guide |
| `Ctrl+F` | Rechercher |
| `Ctrl+E` | [[export_excel]] |
| `F5` | Relire les données |
| `Enter` | Ouvrir la fenêtre de la ligne sélectionnée |
| `Delete` | Supprimer les lignes sélectionnées |

## En cas de problème

| Ce que vous voyez | Ce qu’il faut faire |
| Un article manque dans la liste d’un nouveau dossier | Il a déjà un dossier. Cherchez-le avec la recherche |
| Le code FN existe déjà | Il appartient à un autre article. Prenez un autre code |
| Le conteneur est déjà saisi | Sélectionnez-le dans la liste et utilisez [[update_shipment]] |
| Un rapport ne peut pas être écrit | Fermez-le dans Excel ou Word, puis exportez de nouveau |
| La mise à jour a échoué | Vérifiez la connexion, puis cliquez sur [[drive_check_updates]] |
| Des données ont disparu après une erreur | Restaurez la dernière sauvegarde de sécurité : {ref:data} |
| La fenêtre est trop grande pour l’écran | Menu [[settings]], [[display_size]] : choisissez un pourcentage plus petit |
| Une erreur inattendue | Menu [[help_menu]], [[open_log]] : le fichier `oudex_flow.log` dit ce qui s’est passé |
