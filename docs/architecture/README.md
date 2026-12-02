# Architecture RessourcePlanner

Ce dossier regroupe les décisions d'architecture durables de RessourcePlanner.

L'objectif n'est pas de dupliquer toute la documentation technique du dépôt, mais de rendre faciles à retrouver :

- l'architecture actuelle;
- les décisions structurantes;
- les raisons derrière ces décisions;
- les conséquences importantes pour les développements futurs.

Les conversations ChatGPT, analyses ponctuelles et discussions de PR peuvent aider à prendre une décision, mais une décision d'architecture durable ne devrait pas rester uniquement dans une conversation.

---

## 1. Documentation d'architecture existante

Plusieurs documents existants décrivent déjà des parties importantes de l'architecture.

### Runtime Web V2

Voir :

- `../REACT_V2_DEV.md`
- `../../PLANNING_ENGINE_CUTOVER.md`

Principes actuels importants :

```text
React
  ↓
FastAPI
  ↓
Application / Domain
  ↓
Infrastructure
  ↓
SQLAlchemy / base de données / intégrations externes
```

Le backend Python reste autoritaire pour les règles métier de planification et de capacité.

### Demandes V2

Voir :

- `../DEMANDS_V2_ARCHITECTURE.md`
- `ADR-001-separate-requirement-target-from-shift-assignment.md`
- `ADR-002-request-line-periods-and-identities.md`
- `ADR-003-immutable-approved-authorization.md`
- `ADR-004-candidate-approval-and-active-plan.md`
- `ADR-005-canonical-demand-requester-identity.md`
- `ADR-006-global-planning-mutation-version.md`
- `ADR-007-reservable-non-human-resources.md`
- `ADR-008-delivery-planning-boundary.md`
- `ADR-009-persistent-cancellation-intent.md`
- `ADR-010-line-approval-scopes-and-quorum.md`
- `ADR-011-sql-server-authoritative-database.md`
- `ADR-012-preprovision-app-users-before-oidc-link.md`
- `ADR-013-work-package-weekly-load-and-medium-term-boundaries.md`
- `ADR-014-production-break-glass-administrator.md`
- `ADR-015-canonical-work-package-resource-class.md`
- `ADR-016-shift-owned-ad-hoc-asset-assignment.md`
- `ADR-017-erp-project-manager-and-rp-co-managers.md`
- `ADR-018-asset-reservation-contexts-and-physical-occupation.md`
- `ADR-019-work-package-load-intervals-and-derived-lifecycle.md`
- `ADR-020-operational-responsibility-hierarchy-and-approved-context.md`
- `ADR-021-class-scoped-holiday-availability-rules.md`
- `ADR-022-operational-planning-window-overrides.md`
- `ADR-023-verification-lifecycle-and-story-closure.md`
- `ADR-024-medium-term-work-package-cycle-demand-projection-and-erp-cutoff.md`
- `ADR-025-project-task-preferred-resource-and-deterministic-recommendation-ranking.md`
- `ADR-026-asset-assignment-authority-and-computed-shift-propagation.md`
- `ADR-027-planning-visibility-role-and-authorized-scope.md`
- `ADR-028-competency-class-grouping-and-non-additive-capacity.md`
- `ADR-029-explicit-period-inheritance-and-same-resource-constraint.md`
- `ADR-030-module-read-capabilities-and-indirect-data-access.md`
- `ADR-031-quick-shift-persistent-date-exclusions.md`
- `ADR-032-continuous-vehicle-resource-period.md`
- `ADR-033-daily-acumatica-sync-and-safe-recovery.md` — Accepted, ASTRA-643; [contrat de livraison et d'exploitation](ASTRA-643-implementation-contract.md).
- `ADR-034-work-queue-returns-and-post-approval-need-reduction.md` — Accepted, ASTRA-778; retours vers la File de Travail, préservation explicite de couverture et réduction durable post-approbation.
- `ADR-035-placement-not-before-approved-residual.md` — Accepted, ASTRA-777; début opérationnel durable de placement du reliquat approuvé, distinct de la fenêtre autorisée.
- `ADR-036-project-communication-provenance-v2.md` — Accepted, #855; provenance communication v2 par Shift, heures standard canoniques, actifs associés et compatibilité historique P0/P1/P2.
- `ADR-037-project-communication-provenance-v4-and-shift-deltas.md` — Accepted, #889; provenance v4 par Shift, deltas métier explicites et empreintes historiques préservées.
- `ADR-038-emergency-broadcasts-and-ephemeral-presence.md` — Accepted, ASTRA-894; diffusion d’urgence SQL durable, acquittement par AppUser et présence éphémère; [contrat de livraison et d’exploitation](ASTRA-894-implementation-contract.md).
- [ADR-039-mandatory-superintendent-cc-and-recipient-provenance-v5.md](ADR-039-mandatory-superintendent-cc-and-recipient-provenance-v5.md) — Accepted, ASTRA-869; CC Surintendant obligatoire, provenance v5/P5, correction du courriel employé et génération projet uniquement au cutover.
- [ADR-040-production-availability-and-blocking-work-containment.md](ADR-040-production-availability-and-blocking-work-containment.md) — Accepted, ASTRA-910 / #910; confinement borné des attentes SQL/auth, liveness indépendante et reprise sûre; [contrat de correction et d’acceptation](ASTRA-910-reliability-correction-contract.md).

Chaîne métier actuelle :

```text
Project
└── WorkforceRequest
    └── RequestLine
        └── ResourceRequirement
            └── Shift
```

`WorkPackage` est une référence de contexte/portée optionnelle, notamment portée par `RequestLine` pour les demandes multi-lignes. Les périodes appartiennent métier à la ligne. Le besoin/budget, la cible automatique et les ressources réellement affectées restent des concepts distincts.

Depuis #13, la demande candidate, la révision approuvée immuable et le plan actif sont également séparés. Depuis #328, le demandeur canonique est distinct de l'acteur authentifié, de la ressource planifiable et des contacts métier. #329 compose ces éléments dans une projection de détail backend sans nouvel agrégat persistant.

ADR-029 étend les périodes de #655 : la quantité est dérivée du maître applicable, confirmation et ressource proposée portent un mode d'héritage explicite, et `SAME_AS_PERIOD` devient une contrainte sur les `Shift.resource_id` réels d'une composante de périodes cumulatives humaines de quantité 1. La topologie fait partie de l'autorisation approuvée, les références utilisent l'identité logique de période et l'historique n'est jamais converti silencieusement.

### Concurrence des mutations de planning

Voir :

- `ADR-006-global-planning-mutation-version.md`

Tant que `rebuild()` reste global, les mutations concurrentes pertinentes du planning participent à une révision persistante globale acquise par CAS SQL **avant** leurs lectures décisionnelles. Cette garde protège la cohérence transactionnelle des opérations composites comme #332; elle ne remplace pas les versions métier plus locales lorsqu'elles portent une sémantique distincte.


### Disponibilité et dérogation de fenêtre Planning

Voir :

- `ADR-021-class-scoped-holiday-availability-rules.md`
- `ADR-022-operational-planning-window-overrides.md`

ADR-021 fixe la sémantique des fériés ciblés par classes sans modifier les fériés globaux ou individuels historiques. ADR-022 introduit une dérogation opérationnelle persistante de fenêtre, distincte de l'approbation de demande et du consentement hors horaire, tout en conservant les contrats de concurrence et de quorum existants.

ADR-034 fixe les commandes REQUEST de retour vers la File de Travail et de réduction définitive : un slot approuvé porte une intention opérationnelle persistante (`AUTO`, `PRESERVE_EXISTING`, `QUEUED`), les retours préservent le besoin approuvé tout en contrôlant la génération, et une réduction post-approbation append-only diminue le besoin courant effectif sans réécrire l'autorisation historique. Le résolveur effectif est partagé par matérialisation, resync, moteur, File et lectures; les réapprobations conservent les réductions par défaut et ne les absorbent qu'explicitement.

ADR-004 amendment #781 (Accepted) précise la frontière proposition → plan actif : une ressource proposée demeure advisory après approbation; seul un choix Planning autorisé peut établir la cible opérationnelle durable. Les plans historiques sont préservés pendant la transition et les décisions existantes de cible restent sous l'autorité de l'intention persistante.

ADR-035 ajoute à ce même slot stable un `placement_not_before_date` nullable pour exprimer une restriction prospective de placement du reliquat. La fenêtre autorisée reste la projection approuvée + widening ADR-022; le cutoff ne la remplace ni ne la rétrécit. Les survivants antérieurs restent valides, tandis que toute nouvelle génération/placement respecte l'intervalle admissible dérivé.

ADR-031 fixe la suppression partielle d'un `QUICK_SHIFT` : les heures du quart supprimé réduisent le besoin, les survivants sont préservés pendant le rebuild de suppression et la date retirée devient une exclusion persistante de génération automatique propre au requirement. Les rebuilds ultérieurs respectent cette exclusion sans modifier la disponibilité globale de la ressource; le dernier quart utilise le cycle canonique `Annulé` plutôt qu'un requirement à zéro heure.

ADR-032 étend `RESOURCE_PERIOD` pour l'attitrage continu de véhicules : une fin `NULL` représente un intervalle ouvert jusqu'à révocation, sans date sentinelle ni seconde autorité. Une provenance persistante distingue les périodes `CONTINUOUS` des `BOUNDED` même après fermeture afin de protéger l'historique; l'état effectif est dérivé par date (`SCHEDULED/ACTIVE/ENDED`), les transferts valident l'état final proposé atomiquement, les détails hors scope restent masqués tout en bloquant la disponibilité, et les readers compatibles nullable doivent être déployés avant l'activation des writes ouverts. ADR-026 reste autoritaire pour qualification, droits et projection vers les `Shift` sans duplication.

### Ressources réservables non humaines

Voir :

- `ADR-007-reservable-non-human-resources.md`
- `ADR-016-shift-owned-ad-hoc-asset-assignment.md`
- `ADR-018-asset-reservation-contexts-and-physical-occupation.md`

ADR-007 est la décision structurante de #291 : les modèles humains et actifs restent distincts, toute réservation physique passe par `AssetRequirement → AssetAllocation`, et la disponibilité physique est unifiée sur les allocations.

ADR-016 étend ce modèle pour `SHIFT_AD_HOC` : un `AssetRequirement` peut appartenir explicitement à un vrai `Shift`, tandis que `AssetAllocation` reste l’unique autorité physique et que le cycle de vie move/split/duplicate/release/delete demeure atomique avec le quart propriétaire.

ADR-018 étend le même modèle à cinq origines explicites (`REQUEST`, `SHIFT_AD_HOC`, `PROJECT_DIRECT`, `SEGMENT`, `RESOURCE_PERIOD`) avec des FK de provenance réelles. Il fixe `AssetAllocation.start_date/end_date` comme dates d’occupation physique, sépare fenêtre autorisée, budget `usage_hours` et occupation, conserve `operator_resource_id` comme autorité opérateur et réutilise le `planning_version` global sans version Asset parallèle.

ADR-026 précise #615 : une attribution physique manuelle exige `manage_planning` **et** l’admissibilité #534 sur l’unité réelle; l’administration de cette autorité relève de `admin_settings`. Les réservations projet/segment/ressource sont projetées vers les `Shift` sans nouvelle allocation, la désignation d’un opérateur projet porte sur toute la période de l’allocation, `SEGMENT` accepte désormais un opérateur facultatif avec diagnostic de qualification et les nouvelles créations `RESOURCE_PERIOD` interdisent le projet tout en conservant la lecture des données historiques.

### Authentification et autorisation

Voir :

- `../AUTH_RBAC.md`
- `../OIDC_ACUMATICA_VALIDATION.md`
- `../IDENTITY_PREPROVISIONING.md`
- `ADR-012-preprovision-app-users-before-oidc-link.md`

ADR-012 fixe la cible de pré-provisionnement : `AppUser` existe avant le premier login OIDC, la paire `(issuer, subject)` est optionnelle jusqu'à la première liaison, `erp_user_id` persiste le `RP_Users.UserID` choisi par l'ADMIN, et le login OIDC devient une opération de liaison uniquement.

ADR-027 fixe la visibilité du Planning comme une politique backend distincte du simple filtre UI : RBAC ∩ périmètre autorisé ∩ filtres demandés. Il interdit le global aux chargés de projet et techniciens seuls, définit la visibilité technicien par couples exacts projet/jour, compose `COORDINATOR + mine` depuis les relations canoniques de coordination et d'approbation courante, et impose des projections minimales sans propagation transitive des droits.

ADR-030 étend la sécurité de lecture au-delà du Planning : `read_demands`, `read_projects` et `read_work_packages` sont des capacités positives séparées de `read`. Elles ferment les catalogues, détails et projections indirectes au technicien seul, conservent l'union des droits multirôles (y compris la compatibilité explicite de `DELIVERY_CONTRIBUTOR`) et protègent les vues personnelles/Planning limitées d'ADR-027.

### Moyen terme / WorkPackages

Voir :

- `ADR-013-work-package-weekly-load-and-medium-term-boundaries.md`
- `ADR-015-canonical-work-package-resource-class.md`
- `ADR-019-work-package-load-intervals-and-derived-lifecycle.md`
- `ADR-024-medium-term-work-package-cycle-demand-projection-and-erp-cutoff.md`
- `ADR-028-competency-class-grouping-and-non-additive-capacity.md`

ADR-013 fixe la frontière de #502 : `TaskCatalogEntry` est la tâche ERP de référence des WorkPackages, `planned_hours` reste leur charge totale, tandis que le budget ERP, la charge Moyen terme, les `Shift` du Planning et le forecast Delivery restent des autorités distinctes. ADR-019 supersède partiellement son ancien modèle de répartition hebdomadaire obligatoire : l’intention persistée devient une collection facultative d’intervalles datés, le solde non explicitement positionné est dérivé automatiquement sur toute la période et le statut WorkPackage devient une projection read-only du cycle de vie.

ADR-015 fixe la qualification métier du WorkPackage comme une référence canonique persistée vers `ResourceClassConfig`, distincte de `TaskCatalogEntry.resource_class_code`. La classe de la tâche ERP peut initialiser ou suggérer une valeur, mais ne constitue jamais un fallback dynamique après persistance.

ADR-024 étend le Moyen terme de #614 : le cycle WorkPackage devient explicitement réversible sans propagation, les demandes sont projetées par ligne/période avec un total demandé non double compté, et le mode Budget restant utilise un cutoff ERP réussi par tâche, inclusif au jour, appliqué après projection journalière de la charge.

ADR-028 étend cette lecture pour #619 : une compétence peut être regroupée facultativement sous une classe sans modifier l'éligibilité, les heures demandées sont comparées à la capacité brute de leurs détenteurs, et les lignes multi-compétences sont explicitement non additives avec diagnostic de qualification commune plutôt qu'une promesse de faisabilité.

### Base de données et migration

Voir :

- `../SQL_SCHEMA_V1.md`
- `../SQL_CUTOVER_RUNBOOK.md`
- `../PRE_CUTOVER_MODEL_FREEZE.md`

### Acumatica

Voir :

- `../ACUMATICA_PHASE1.md`
- `../ACUMATICA_RESOURCE_FOUNDATION.md`
- `../ACUMATICA_EMBEDDING.md`

### Responsabilité opérationnelle

Voir :

- `ADR-020-operational-responsibility-hierarchy-and-approved-context.md`
- `ADR-017-erp-project-manager-and-rp-co-managers.md`

ADR-020 étend #289 avec des overrides projet, besoin/segment et quart. Pour les plans issus d'une demande approuvée, l'héritage est capturé à l'approbation et ne relit pas dynamiquement la demande candidate, la tâche, le projet local ou le principal ERP. ADR-017 reste autoritaire pour définir et résoudre le principal ERP et les co-chargés; ADR-020 remplace uniquement l'ancienne hiérarchie limitée du responsable opérationnel.

### Communications et intégrations

Voir :

- `../M365_GRAPH_COMMUNICATIONS.md`
- les modules sous `app/infrastructure/m365/`
- les modules sous `app/infrastructure/smtp/`

### Delivery / Verification

Voir :

- `../FUTURE_DELIVERY_VERIFICATION.md`
- `ADR-008-delivery-planning-boundary.md`
- `ADR-023-verification-lifecycle-and-story-closure.md`

ADR-008 fixe la frontière de #362 : Delivery reste distinct de Planning, les Shift représentent de la capacité réservée plutôt que des actuals, les heures actuelles du WorkPackage ne sont pas un budget approuvé, et Delivery possède sa propre progression, concurrence et autorisation.

ADR-023 fixe la frontière de #363 : Verification reste distinct de Delivery et Planning, la fermeture d'une Story exige une décision explicite mais pas un PASS, les exigences ont une phase unique et des révisions immuables, les exécutions restent historiques, la concurrence Verification est propre au WorkPackage et les preuves initiales sont référencées par liens HTTPS.

---

## 2. Architecture Decision Records (ADR)

Un ADR documente une décision d'architecture importante et durable.

Un ADR ne sert pas à décrire tout ce qui a été développé. Il sert à conserver la réponse à une question du type :

> « Pourquoi l'application fonctionne-t-elle de cette façon plutôt que selon une autre approche raisonnable? »

Exemples de sujets appropriés :

- séparation entre deux concepts métier;
- choix d'une frontière entre frontend et backend;
- structure d'un modèle de données;
- stratégie d'authentification;
- choix d'une intégration externe;
- stratégie de migration;
- changement important d'un contrat API;
- choix affectant plusieurs fonctionnalités futures.

Exemples qui ne nécessitent normalement pas d'ADR :

- correction de bug locale;
- renommage de variable;
- ajout d'un champ simple;
- changement UX limité;
- optimisation interne sans conséquence architecturale;
- détail d'implémentation entièrement contenu dans une issue.

---

### ADR acceptés actuels

| ADR | Décision |
|---|---|
| ADR-001 | séparer cible automatique du besoin et affectation réelle des quarts |
| ADR-002 | périodes métier par `RequestLine` et identités stables |
| ADR-003 | révision approuvée immuable comme preuve d'autorisation |
| ADR-004 | séparer demande candidate, autorisation approuvée et plan actif; amendement #781 accepté : une ressource proposée reste advisory jusqu'à une décision Planning explicite |
| ADR-005 | identité canonique du demandeur distincte de l'acteur authentifié |
| ADR-006 | sérialiser les mutations concurrentes du planning par une révision globale persistante/CAS SQL tant que le rebuild reste global |
| ADR-007 | séparer les actifs réservables des ressources humaines tout en partageant l'orchestration Planning; occupation initiale exclusive à la journée |
| ADR-008 | séparer Delivery de Planning; WorkPackage comme jonction, capacité Planning read-only, progression/forecast et concurrence Delivery propres |
| ADR-009 | persister l’intention d’annulation sur WorkforceRequest, décider selon la matérialisation réelle et séparer CAS de demande de CAS planning |
| ADR-010 | routage par `ApprovalScope` et quorum ET entre lignes / OU entre approbateurs admissibles, sans matérialisation partielle |
| ADR-011 | SQL Server comme base de référence intégration/staging/production; SQLite réservé au local/test lorsque sa sémantique suffit |
| ADR-012 | pré-provisionner `AppUser` avant OIDC; paire OIDC optionnelle 0..1, `erp_user_id` explicite et premier login limité à la liaison |
| ADR-013 | rattacher les WorkPackages à `TaskCatalogEntry`, persister leur charge hebdomadaire et séparer budget ERP, Moyen terme, Planning et Delivery |
| ADR-014 | conserver un `AppUser ADMIN` d'urgence distinct d'OIDC/dev, avec credential hashé, session serveur/CSRF communs, audit et protection du dernier accès |
| ADR-015 | persister la classe canonique du WorkPackage indépendamment de la classification de sa tâche ERP, sans fallback dynamique |
| ADR-016 | conserver `AssetAllocation` comme autorité physique et représenter les affectations d’actifs ad hoc par un `AssetRequirement` appartenant au `Shift` |
| ADR-017 | conserver le principal sous autorité ERP, persister seulement les co-chargés RP et résoudre les deux par une projection backend canonique |
| ADR-018 | conserver `AssetRequirement → AssetAllocation` pour cinq contextes explicites, séparer fenêtre/budget/occupation et garder opérateur, disponibilité et concurrence sous les autorités Planning existantes |
| ADR-019 | persister des intervalles WorkPackage explicites facultatifs, dériver le solde automatique sur toute la période et projeter le statut depuis le cycle de vie |
| ADR-020 | résoudre le responsable opérationnel par une hiérarchie Shift → besoin → demande → tâche → projet local → principal ERP, en figeant l’héritage approuvé |
| ADR-021 | cibler les jours fériés par classes de ressources sans remplacer les règles globales ou individuelles |
| ADR-022 | persister une dérogation opérationnelle de fenêtre Planning distincte de l'approbation et du consentement hors horaire |
| ADR-023 | séparer Verification de Delivery/Planning, imposer une décision à la fermeture Story et conserver révisions, exécutions et preuves historiques |
| ADR-024 | rendre le cycle WorkPackage réversible sans propagation, projeter les demandes par ligne/période et calculer le budget restant depuis un cutoff ERP réussi par tâche |
| ADR-025 | persister une ressource attitrée locale par tâche projet et classer les recommandations par catégories déterministes sans passe-droit |
| ADR-026 | combiner capacité Planning et autorité #534 pour les mutations d’actifs, projeter les réservations autonomes vers les quarts sans dupliquer l’occupation et préserver la compatibilité historique |
| ADR-027 | rendre la visibilité Planning backend-authoritative par rôle et périmètre, avec couples projet/jour technicien, union coordonnateur `mine` et projections minimales sans propagation transitive |
| ADR-028 | regrouper facultativement les compétences par classe et comparer les heures demandées à une capacité brute non additive, avec logique multi-compétences ET |
| ADR-029 | rendre l'héritage de période explicite et imposer SAME_AS_PERIOD sur la ressource réelle des quarts, avec topologie approuvée et historique préservé |
| ADR-030 | séparer les capacités de lecture Demandes/Projets/WorkPackages et interdire les accès indirects au technicien seul, sans casser les vues personnelles et les droits multirôles |
| ADR-031 | préserver les suppressions QUICK_SHIFT par exclusions de date persistantes et réduction du besoin propre au Quick Shift |
| ADR-032 | représenter l'attribution continue de véhicule par RESOURCE_PERIOD ouvert, avec révocation/transfert explicites et occupation physique unique |
| ADR-033 | exécuter la synchronisation quotidienne Acumatica avec occurrence durable, claim/lease SQL et reprise sûre |
| ADR-034 | séparer retour de quart, retour de segment et réduction définitive post-approbation, avec intentions de slot, File de Travail et besoin effectif durable |
| ADR-035 | persister un début opérationnel de placement du reliquat approuvé, distinct de la fenêtre autorisée et réutilisant l'intention stable du slot |
| ADR-036 | conserver la provenance communication v2 par Shift, les heures standard et les actifs associés, sans réécrire l'historique |
| ADR-037 | établir la provenance v4 et les deltas par identité de Shift depuis le dernier instantané communiqué de la semaine |
| ADR-038 | diffuser une urgence SQL durable aux utilisateurs actifs, avec présence éphémère et acquittement individuel |
| [ADR-039](ADR-039-mandatory-superintendent-cc-and-recipient-provenance-v5.md) | imposer le CC global Surintendant avec provenance v5/P5, correction canonique des courriels et cutover vers la génération projet, sans delta dû au seul changement de destinataires |
| [ADR-040](ADR-040-production-availability-and-blocking-work-containment.md) | contenir le blocage SQL/auth hors boucle événementielle par admission bornée, séparer liveness/readiness et livrer observabilité, reprise UI et correction causale sous gates indépendants |

Les ADR répertoriés ci-dessus sont en statut `Accepted`. ADR-006 reste le socle de concurrence globale. ADR-012 guide les prochaines tranches identité : `AppUser` est l'autorité locale une fois créé et aucune identité OIDC ne crée elle-même un compte. ADR-011 établit SQL Server comme base de référence d'exploitation et réserve SQLite aux usages local/test adaptés. ADR-010 guide #276 pour la multi-approbation par ligne et ses référentiels. ADR-007 guide #291 pour les actifs réservables. ADR-008 guide #362 : `DeliveryPlan`/Epics/Stories restent distincts des `Shift`, les heures WorkPackage actuelles sont une référence de planification et non un budget approuvé, et Delivery consomme une projection read-only du plan actif/approuvé. ADR-015 guide #524 : `WorkPackage.resource_class_code` devient l'autorité de qualification métier du WorkPackage, distincte de la classification ERP de sa tâche. ADR-016 guide #560 : toute réservation physique reste un `AssetAllocation` porté par un `AssetRequirement`, y compris lorsqu’il est créé ad hoc depuis un `Shift`. ADR-017 guide #573 : le principal demeure sous autorité ERP, les co-chargés sont des nominations RP distinctes, et les scopes/projections doivent partager une résolution canonique sans dériver de permissions. ADR-018 guide #575 : les contextes d’actifs restent des `AssetRequirement` explicites, `AssetAllocation` reste l’autorité physique des dates et de l’unité, et fenêtre autorisée, budget d’usage et occupation réelle ne sont jamais confondus. ADR-019 guide #591 : les intervalles explicites WorkPackage sont facultatifs, le solde est dérivé sans seconde autorité persistée et le statut est read-only et dérivé. ADR-020 guide #594 : le responsable opérationnel suit une hiérarchie unique `Shift → ResourceRequirement → WorkforceRequest → TaskCatalogEntry → Project local → principal ERP`, l’héritage d’un plan approuvé est figé dans son contexte autorisé, et ADR-017 reste autoritaire pour le principal ERP et les co-chargés hors de ce remplacement ciblé. ADR-021 et ADR-022 guident #613 pour les fériés ciblés et les dérogations de fenêtre. ADR-023 guide #363 : la décision de vérification devient obligatoire à la fermeture d'une Story, les tests restent versionnés et historiques, et Verification possède sa propre concurrence et ses propres permissions. ADR-024 guide #614 : les transitions terminales WorkPackage deviennent explicitement réversibles sans propagation, les heures demandées représentent la proposition courante enregistrée et le mode Budget restant applique un cutoff ERP par tâche après projection journalière. ADR-025 guide #617 : `TaskCatalogEntry` porte une préférence locale vers `Resource`, distincte des responsabilités/RBAC/affectations, et le recommender classe les candidats par catégories déterministes où disponibilité prudente, classe et compétences restent obligatoires pour être pleinement recommandé. ADR-026 guide #615 : l’attribution directe d’une unité exige à la fois `manage_planning` et l’admissibilité #534 courante, l’héritage sur les quarts reste une projection calculée sans seconde réservation physique, `SEGMENT` peut rester sans opérateur et les nouvelles réservations `RESOURCE_PERIOD` n’acceptent plus de projet sans réécrire l’historique. ADR-027 guide #618 : la visibilité Planning est résolue côté backend à partir du RBAC et des relations métier canoniques; les techniciens voient uniquement leurs voisins sur les couples projet/jour réellement travaillés et `COORDINATOR + mine` combine ressources coordonnées, coordination effective et approbation du cycle courant sans élargissement transitif. ADR-028 guide #619 : le rattachement compétence → classe reste analytique, la pression par compétence provient des demandes humaines courantes, la capacité reste brute selon disponibilités et les lignes de compétences sont non additives, y compris pour les exigences en logique ET. ADR-029 guide #655 : la `RequestLine` reste l'autorité maître des périodes modernes, les modes d'héritage sont persistés et résolus par le backend, `SAME_AS_PERIOD` vise l'identité logique de période et contraint atomiquement la ressource réelle des quarts d'une composante approuvée. ADR-030 guide #706 : des capacités positives de lecture distinctes sont vérifiées avant toute divulgation directe ou indirecte, le technicien seul conserve Mon horaire/Planning restreint et la composition des autres rôles demeure explicitement additive.

---

## 3. Convention de nommage

Les ADR sont numérotés séquentiellement :

```text
ADR-001-titre-court.md
ADR-002-titre-court.md
ADR-003-titre-court.md
```

Utiliser :

- un numéro sur trois chiffres;
- un titre court;
- des mots séparés par des tirets;
- un nom décrivant la décision, pas l'issue.

Exemple :

```text
ADR-004-separate-requirement-target-from-shift-assignment.md
```

Le numéro ADR ne correspond pas au numéro de GitHub Issue.

---

## 4. Statut d'un ADR

Chaque ADR possède un statut.

Valeurs recommandées :

- `Proposed` — décision encore en discussion;
- `Accepted` — décision retenue et applicable;
- `Superseded` — remplacée par une décision plus récente;
- `Deprecated` — encore présente historiquement mais ne doit plus guider de nouveaux développements.

Ne pas modifier silencieusement une décision `Accepted` importante pour lui faire dire autre chose.

Si l'architecture change substantiellement, créer généralement un nouvel ADR et marquer l'ancien comme `Superseded`.

---

## 5. Format recommandé

Utiliser le format suivant.

```md
# ADR-NNN — Titre

Status: Proposed | Accepted | Superseded | Deprecated
Date: YYYY-MM-DD

## Context

Quel problème ou quelle ambiguïté architecturale doit être résolu?

Décrire uniquement le contexte nécessaire pour comprendre la décision.

## Decision

Quelle décision a été prise?

Cette section doit être suffisamment précise pour guider un développeur futur.

## Alternatives considered

Quelles autres options réalistes ont été considérées?

### Option A

Résumé.

### Option B

Résumé.

## Consequences

### Positive

- conséquence;
- conséquence.

### Trade-offs / negative

- compromis;
- contrainte.

## Implementation notes

Informations importantes pour l'implémentation, sans transformer l'ADR en spécification détaillée.

## References

- GitHub Issue #...
- PR #...
- document lié
```

Toutes les sections ne sont pas obligatoires si elles n'apportent rien, mais `Context`, `Decision` et `Consequences` devraient presque toujours être présentes.

---

## 6. Workflow ADR

Le workflow recommandé est :

```text
question architecturale
        ↓
analyse
        ↓
ADR Proposed
        ↓
décision
        ↓
ADR Accepted
        ↓
implémentation
        ↓
PR / tests / CI
```

Pour une décision simple, l'ADR peut être créé directement en statut `Accepted`.

Pour une décision importante ou contestable :

1. créer ou rédiger l'ADR en `Proposed`;
2. faire l'analyse architecturale;
3. mettre à jour la section `Decision`;
4. passer le statut à `Accepted`;
5. seulement ensuite laisser le développement dépendant de cette décision se poursuivre.

---

## 7. Utilisation avec les agents

### Product Owner

Le Product Owner décide quand une question mérite une décision durable.

Il n'a pas besoin de rédiger lui-même tous les détails techniques de l'ADR.

### Architecte

Lorsqu'une analyse architecturale aboutit à une décision durable, l'architecte devrait produire ou proposer le contenu de l'ADR.

Le rapport d'analyse complet peut être beaucoup plus long que l'ADR.

L'ADR doit conserver seulement :

- le contexte utile;
- la décision;
- les alternatives importantes;
- les conséquences.

### Développeur

Avant un changement architectural significatif, le développeur doit consulter ce dossier et les documents liés.

Si un ADR `Accepted` couvre déjà la question, il doit le suivre.

Si l'implémentation nécessite de contredire un ADR `Accepted`, le développeur doit s'arrêter et demander une décision plutôt que modifier silencieusement l'architecture.

---

## 8. Relation avec les GitHub Issues

Les GitHub Issues restent la source principale pour :

- les besoins;
- les travaux à effectuer;
- le découpage;
- les priorités;
- l'état d'avancement.

Les ADR répondent à une autre question :

```text
GitHub Issue
    ↓
Que doit-on construire?

ADR
    ↓
Quelle décision architecturale doit guider sa construction?
```

Une issue peut référencer zéro, un ou plusieurs ADR.

Un ADR peut être pertinent pour plusieurs issues.

---

## 9. Relation avec AGENTS.md

`AGENTS.md` définit comment un agent doit travailler dans le dépôt.

Ce dossier définit les décisions architecturales qu'il doit respecter.

En résumé :

```text
GitHub Issues  → quoi construire
AGENTS.md      → comment travailler
architecture/  → pourquoi l'architecture est ainsi
code + tests   → ce qui est réellement implémenté
```

---

## 10. Principe de maintenance

Ne pas créer un ADR pour chaque changement.

Créer un ADR lorsqu'une décision :

- est structurante;
- aura probablement un impact sur plusieurs développements futurs;
- possède plusieurs options raisonnables;
- serait difficile à comprendre uniquement en lisant le code;
- mérite d'être connue par un futur développeur avant de modifier le système.

Un petit nombre d'ADR utiles et maintenus vaut mieux qu'une grande collection de décisions triviales ou obsolètes.
