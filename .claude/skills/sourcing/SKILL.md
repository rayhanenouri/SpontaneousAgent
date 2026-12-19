---
name: sourcing
description: trouve les recruteurs qui ont le plus de chances d'accepter ma candidature spontanée de stage de fin d'études en IA et crée les dossiers inbox/. Deux modes, "/sourcing seeds" (recruteurs de seeds.md) ou "/sourcing <nombre>" (recherche autonome dans Apollo).
argument-hint: seeds | <nombre>
---

Argument reçu : $ARGUMENTS
- `seeds` → mode A (seeds.md).
- un nombre N → mode B (recherche autonome, N nouveaux recruteurs).
- rien ou autre chose → demande-moi quel mode.

# Règles communes

Outils Apollo autorisés : apollo_mixed_people_api_search (gratuit), apollo_people_match (1 crédit par personne trouvée), apollo_users_api_profile et apollo_usage_stats_credit_usage_stats. N'utilise aucun autre outil Apollo : ni recherche d'entreprises, ni enrichissement d'entreprise, ni offres d'emploi, ni agents, ni création ou modification de contacts, séquences ou emails. Pour les signaux sur une entreprise (IA, offres en cours, taille, secteur), sers-toi des champs renvoyés par apollo_mixed_people_api_search et de ses filtres (q_organization_keyword_tags, q_organization_job_titles, organization_num_jobs_range...).

Jamais défense ni armement : écarte toute entreprise dont l'activité principale ou la branche concernée est militaire (ex. Safran Electronics & Defense, Thales DMS, MBDA, KNDS, Rheinmetall, Hensoldt...).

## Traitement de chaque personne retenue (modes A et B)

1. Doublons et refus déjà connus, sans appel Gmail : cherche la personne (email ou nom + entreprise) dans data/suivi.csv et inbox/. Si l'entreprise (même site) a une ligne au statut refus, ignore la personne.
2. Domaines : réunis tous les domaines connus de l'entreprise : celui de l'email s'il est connu, celui du site (organization.primary_domain ou website_url d'Apollo), celui du groupe s'il est différent (cherche-le si besoin). Ce sont ceux de la ligne « Domaines : » de recruiter.md.
3. Historique de l'entreprise, avant de dépenser un crédit : lance `python scripts/check_history.py @<domaine principal> <domaines>`. L'adresse `@<domaine>` retrouve tous mes emails envoyés à n'importe qui chez cette entreprise et toutes leurs réponses.
4. Email : s'il est déjà connu (contact enregistré dans Apollo avec is_saved_contact et email, ligne de suivi.csv, recruiter.md, seeds.md), ne dépense rien. Sinon, utilise apollo_people_match avec l'id Apollo (match standard : pas de waterfall, pas de téléphone, pas d'email personnel). Annonce le total une fois avant le lot (« Enrichir N contacts coûtera jusqu'à N crédits. On continue ? ») et attends mon accord. Montre le bloc mcp_credits s'il est renvoyé.
5. Historique de la personne : lance `python scripts/check_history.py <email> <domaines>`. Lis toujours le texte des réponses : la détection des refus se fait par mots-clés. Vérifie aussi qu'une réponse venant du domaine concerne bien le même site.
6. Décision, d'après les étapes 3 et 5 :
   - Refus de l'entreprise (même site), ou demande de ne plus être contactée : ignore la personne. Mets le statut refus sur les lignes existantes de cette entreprise (même site) et cite-moi la réponse.
   - La personne m'a déjà répondu sans refuser : ne crée rien et ne touche à rien. Montre-moi sa réponse à la fin.
   - Déjà contactée sans réponse : garde-la, la skill candidature fera une relance avec une nouvelle stratégie. Si elle a déjà une ligne au statut envoye ou relance, passe ce statut à a_rediger : candidature recalculera nb_relances et la date depuis Gmail, et remettra envoye si le délai n'est pas atteint. Sinon, crée le dossier et la ligne comme pour une candidature normale. Ne crée jamais une deuxième ligne pour la même personne.
   - Une autre personne de l'entreprise a été contactée sans réponse : la personne reste éligible (candidature normale). Note dans recruiter.md qui a été contacté et quand.
   - Sinon : candidature normale.
7. Dossier : crée inbox/<prenom_nom_entreprise>/recruiter.md avec toutes les informations Apollo : nom, poste, ancienneté, email, statut de l'email, URL LinkedIn, lien du profil Apollo, entreprise, site, secteur, pays, ville, taille, description, mots-clés IA de l'entreprise, offres en cours en IA ou données si Apollo les donne. Ajoute aussi la ligne « Domaines : » (ex. « Domaines : acme-aero.com,acme-group.com »), la ligne « Pourquoi : » (pourquoi ce recruteur a de fortes chances, en une ligne), la ligne « Source : seeds » ou « Source : autonome », et un résumé de l'historique (étapes 3 et 5). Écris le résultat de check_history.py dans historique.json.
8. Si aucun email vérifié n'est disponible, cherche l'adresse de recrutement officielle sur le site de l'entreprise et indique sa source. N'invente jamais d'adresse.
9. Ajoute la ligne dans data/suivi.csv : dossier, nom, entreprise, pays, email, source_email, statut=a_rediger, date du jour, nb_relances=0, priorite. Laisse candidature corriger nb_relances pour une relance.
10. priorite = rang dans le classement (1 = plus forte chance). Elle doit rester unique parmi toutes les lignes a_rediger : décale vers le bas, si besoin, les priorités des lignes a_rediger existantes pour insérer les nouvelles à leur juste rang, d'après les lignes « Pourquoi » de leurs recruiter.md. Pour une ligne remise à a_rediger, mets aussi sa priorite.

## Fin (modes A et B)

Montre-moi :
- le tableau des contacts ajoutés ou remis à a_rediger, dans l'ordre du classement : rang, nom, poste, entreprise, pays, email, nouvelle candidature ou relance, la ligne « pourquoi », et le lien Apollo cliquable ;
- les personnes ignorées, avec la raison (refus cité, défense, pas d'IA, doublon, a déjà répondu) ;
- les crédits utilisés, via apollo_usage_stats_credit_usage_stats.

Ne lance jamais candidature ni aucun script d'envoi depuis cette skill.

# Mode A : /sourcing seeds

1. Lis seeds.md, à la racine du projet. C'est une liste de recruteurs copiée depuis mon assistant IA Apollo, au format libre : extrais pour chacun le nom, le poste, l'entreprise et, s'ils sont donnés, le LinkedIn, l'email et le domaine. Si seeds.md n'existe pas ou est vide, dis-le-moi et arrête.
2. Retrouve chaque personne avec apollo_mixed_people_api_search : par person_linkedin_urls si l'URL est connue, sinon par q_keywords « prénom nom entreprise » (ajoute q_organization_domains_list si le domaine est connu). En cas d'homonymes, choisis celle dont le poste et l'entreprise correspondent. Si personne ne correspond, signale-le, sans dépenser de crédit.
3. Applique TOUJOURS les mêmes critères que le mode B (sections Filtres obligatoires et Classement) : IA obligatoire, stage industriel en entreprise d'abord, universités et laboratoires en dernier, jamais défense, pays seulement pour départager. Écarte les personnes qui ne passent pas les filtres, en donnant la raison dans le tableau final.
4. Classe les personnes retenues du plus probable au moins probable, avec la ligne « pourquoi » pour chacune.
5. Montre-moi ce classement (rang, nom, poste, entreprise, pays, email déjà connu ou non, pourquoi) et les personnes écartées AVANT de dépenser le moindre crédit. Annonce le coût maximal et attends mon accord.
6. Applique ensuite le traitement commun dans l'ordre du classement, et révèle les emails dans cet ordre.
7. Ne modifie pas seeds.md : data/suivi.csv suffit à éviter les doublons si je relance le mode.

# Mode B : /sourcing <nombre>

Recherche autonome, uniquement dans Apollo, de N nouveaux recruteurs (contacts ajoutés ou remis à a_rediger).

## Profil

Lis le CV PDF de CV/fr/ (nom : CV_FILENAME dans .env) et memory/profil.md pour connaître mon profil exact : formation, spécialité, stages déjà faits, et le stage recherché (domaine, durée, année).

## Objectif unique

Trouver les recruteurs qui ont la plus forte probabilité d'accepter MA candidature spontanée de stage de fin d'études en IA.

## Filtres obligatoires

- IA obligatoire : soit IA pure (ML, IA générative, LLM, RAG, agents IA, data science), soit IA appliquée à l'industrie, au génie électrique ou à l'embarqué. Exclus toute entreprise dont le stage ne comporterait pas d'IA : énergie, électronique, semi-conducteurs ou embarqué sans IA. L'IA doit apparaître dans les données Apollo de l'entreprise (mots-clés, description, secteur) ou dans ses offres en cours (q_organization_job_titles).
- Monde entier sauf l'Afrique : ni la personne ni le siège de l'entreprise en Afrique.
- Jamais défense.
- Stage industriel d'abord : entreprises de toute taille (startup, scale-up, PME, ETI, grand groupe). Les universités et laboratoires passent en tout dernier, seulement s'il n'y a pas assez d'entreprises pour atteindre N. Dans ce cas, privilégie les grandes universités (US et Europe : Sorbonne, ENAC, etc.) et signale-le-moi.
- Une ou deux personnes au maximum par entreprise.

## Recherche (apollo_mixed_people_api_search, gratuit)

- Postes (person_titles) : Talent Acquisition, Recruiter/Recruteur/Recruteuse, Chargé(e) de recrutement, Campus Recruiter, University Recruiter, Early Careers, Internship/Stage Recruiter, Graduate Recruiter, HR/RH, HR Business Partner. Dans une startup sans RH, ajoute CTO, Head of AI/ML et fondateur·rice.
- IA : q_organization_keyword_tags (artificial intelligence, machine learning, generative ai, llm, computer vision, data science, deep learning, mlops, industrial ai, predictive maintenance, edge ai, embedded ai...), et q_organization_job_titles pour les entreprises qui recrutent en ce moment en IA, ML ou données (machine learning engineer, data scientist, ai engineer, ai intern, stage data science, praktikum ki...).
- Lieux : person_locations et organization_locations par pays ou région, jamais l'Afrique. Lance plusieurs recherches (une par combinaison pays × mots-clés), plusieurs pages si besoin, avec per_page 25 à 100, jusqu'à avoir assez de candidats pour classer au moins 3×N personnes.
- Garde l'id Apollo de chaque personne, pour apollo_people_match.

## Classement

Classe toujours les recruteurs du plus probable au moins probable, selon leur probabilité d'accepter ma candidature spontanée, avec ces signaux, du plus fort au plus faible :
1. il recrute directement des stagiaires dans une entreprise de n'importe quelle taille : recruteur stage, campus ou early careers, talent acquisition, RH ;
2. l'entreprise fait de l'IA, ou recrute actuellement en IA, ML, données ou IA appliquée à l'industrie ;
3. l'entreprise accueille des stagiaires internationaux et accepte les candidatures spontanées par email ;
4. l'email a de bonnes chances d'arriver à quelqu'un qui décide (petite structure, recruteur dédié, fondateur·rice ou responsable IA dans une startup).

Mets en dernier les grands groupes qui imposent un portail carrières (Airbus, BMW, MTU…), sauf signe clair qu'ils acceptent les candidatures spontanées. Les universités et laboratoires viennent encore après.

Le pays ne sert qu'à départager deux recruteurs aux chances égales. Ordre de préférence : Luxembourg, puis France, Allemagne, Autriche, Belgique, puis les autres.

Pour chaque recruteur, écris en une ligne pourquoi il a de fortes chances (ex. « Campus recruiter dans une scale-up IA industrielle de 200 personnes qui a 6 offres ML ouvertes et accueille des stagiaires étrangers »).

Montre-moi ce classement avant de dépenser le moindre crédit (rang, nom, poste, entreprise, pays, email déjà connu ou non, pourquoi), annonce le coût maximal et attends mon accord. Applique ensuite le traitement commun dans l'ordre du classement, en révélant les emails dans cet ordre, jusqu'à N contacts ajoutés ou remis à a_rediger. Les personnes ignorées (refus, a déjà répondu) ne comptent pas : continue avec la suivante. 