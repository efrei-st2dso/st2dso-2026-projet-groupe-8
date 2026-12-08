# Décisions

## 1. Ce qui bloque la mise en production (E1, E4)

### Contexte
Portelune compte trois développeurs salariés et un prestataire ESN en mission pour six mois, avec plusieurs livraisons par semaine et une exigence de correction des CVE critiques en moins de 72 heures (week-end compris). Il faut empêcher toute mise en production unilatérale par l'ESN tout en évitant d'alourdir les livraisons courantes.

### Options étudiées
- **Option A :** Laisser tous les membres pousser sur `main` et effectuer des revues manuelles a posteriori.
- **Option B :** Protéger la branche `main` avec `.github/CODEOWNERS` imposant l'approbation d'au moins un salarié Portelune, couplé à des contrôles CI bloquants (`pytest`, Gitleaks, Trivy, Cosign, Conftest) et à l'environnement GitHub `production` restreint à `main`.
- **Option C :** Exiger deux approbations humaines et un délai d'attente systématique de 24 heures avant chaque déploiement.

### Choix
**Option B** : blocage automatique par les contrôles de sécurité (`app.yml` et `infra.yml`), approbation obligatoire d'un salarié Portelune via `.github/CODEOWNERS` sur `main`, et restriction de l'environnement `production` à la seule branche `main`.

### Options écartées et pourquoi
- **Option A écartée :** viole directement l'exigence **E1**, car le prestataire ESN pourrait pousser du code en production sans contrôle.
- **Option C écartée :** incompatibilité avec l'exigence **E4** (correction d'une CVE critique en moins de 72 heures, week-end compris) et frein inutile aux livraisons fréquentes.

### Risque accepté
En cas d'indisponibilité simultanée des salariés un week-end, une PR de correctif Dependabot attend l'approbation d'un salarié avant fusion ; ce risque est atténué par l'alerte `cve-watch.yml` toutes les 12 heures et l'astreinte tournante des salariés.

### Trace (commit ou run)
- Fichiers `.github/CODEOWNERS`, `.github/dependabot.yml`, `.github/workflows/cve-watch.yml` — Commit `0aba69e` et protection de branche `main`.

## 2. Accès du pipeline à la plateforme et secrets (E2)

### Contexte
Aucun développeur (salarié ou ESN) ne doit connaître de secret Azure ni de secret applicatif (`AGENT_AUTH_SECRET`), et le pipeline doit déployer dans `rg-st2dso-projet-groupe-8` sans stocker d'identifiants longue durée dans GitHub.

### Options étudiées
- **Option A :** Stocker un Service Principal (`AZURE_CREDENTIALS`) et `AGENT_AUTH_SECRET` dans GitHub Secrets.
- **Option B :** Utiliser la fédération **OIDC** entre GitHub Actions et Microsoft Entra ID avec deux identités distinctes (`AZURE_CLIENT_ID_PLAN` en lecture sur PR/`main`, `AZURE_CLIENT_ID_DEPLOY` sur `environment: production`), authentifier le backend Terraform par `use_azuread_auth = true`, et générer `AGENT_AUTH_SECRET` dans **Azure Key Vault** lu au démarrage par l'identité managée de la Container App (`projet-g8-id-portelune`).

### Choix
**Option B** : zéro secret statique dans GitHub Secrets, séparation lecture/écriture via OIDC, et génération/injection directe du secret applicatif entre Terraform, Azure Key Vault (`kv-portelune-khc0jz`) et la Container App.

### Options écartées et pourquoi
- **Option A écartée :** expose des secrets permanents dans les paramètres GitHub (risque de fuite ou de réutilisation) et rend `AGENT_AUTH_SECRET` visible aux administrateurs du dépôt, contrairement à l'exigence **E2**.

### Risque accepté
La valeur du secret généré est enregistrée dans l'état Terraform distant (`portelune.tfstate`) ; ce risque est maîtrisé par le chiffrement au repos du compte Azure Storage et l'accès restreint par Entra ID aux seules identités OIDC du pipeline.

### Trace (commit ou run)
- Fichiers `infra/main.tf`, `infra/backend.tf`, `.github/workflows/infra.yml` — Run `48080458490` (`infra #3`).

## 3. Preuve de ce qui tourne en production (E3)

### Contexte
L'équipe doit pouvoir prouver à tout moment quelle version exacte du code tourne en production et garantir qu'aucune image non validée ou modifiée dans le registre GHCR ne peut être déployée.

### Options étudiées
- **Option A :** Déployer le tag mutable `ghcr.io/...:latest` dans Terraform sans vérification cryptographique.
- **Option B :** Épingler toutes les actions GitHub par SHA complet (40 caractères) et les binaires par SHA-256, signer sans clé chaque image construite sur `main` avec **Cosign** (OIDC Sigstore), attester son **SBOM CycloneDX**, et obliger `infra.yml` à vérifier signature + attestation avant de résoudre et déployer le digest immuable `@sha256:...`.

### Choix
**Option B** : déploiement exclusivement par digest `@sha256` après vérification bloquante `cosign verify` et `cosign verify-attestation --type cyclonedx`.

### Options écartées et pourquoi
- **Option A écartée :** un tag `:latest` peut être écrasé silencieusement dans le registre et ne fournit aucune preuve d'origine ni d'inventaire des dépendances (**E3**).

### Risque accepté
La signature sans clé Sigstore publie l'identité du workflow et le digest dans le journal public Rekor ; cela ne pose aucun problème de confidentialité car le dépôt est public et ne contient aucune donnée personnelle.

### Trace (commit ou run)
- Fichiers `.github/workflows/app.yml` et `.github/workflows/infra.yml` — Runs `projet-app #3` et `infra #3` (`48080458490`).

## 4. Décision libre — Prévention et détection de la dérive d'infrastructure (E5)

### Contexte
Une erreur de configuration IaC (conteneur Blob exposé publiquement, HTTP autorisé) ou une modification manuelle sur Azure compromettrait immédiatement la confidentialité des pièces justificatives des candidats.

### Options étudiées
- **Option A :** Se limiter à des scanners informatifs (`Checkov` / `Trivy config`) sans blocage ni contrôle après déploiement.
- **Option B :** Combiner des scanners informatifs avec des règles **Rego** bloquantes évaluées par **Conftest** sur le plan binaire exporté (`plan.json`) avant tout `apply`, et exécuter quotidiennement le workflow `drift.yml` (`terraform plan -detailed-exitcode`).

### Choix
**Option B** : quatre règles Rego bloquantes (`policy/r1_portelune_security.rego`) testées unitairement (`conftest verify`) et appliquées au plan Terraform (`conftest test plan.json`), complétées par une détection quotidienne de dérive.

### Options écartées et pourquoi
- **Option A écartée :** des contrôles non bloquants n'empêchent pas le déploiement d'une ressource non conforme et laissent passer une modification manuelle non détectée (**E5**).

### Risque accepté
Une dérive survenant entre deux exécutions quotidiennes de `drift.yml` peut subsister jusqu'à 24 heures ; ce risque est réduit par l'accès en lecture seule du portail Azure pour les membres du groupe.

### Trace (commit ou run)
- Fichiers `policy/r1_portelune_security.rego`, `policy/r1_portelune_security_test.rego`, `.github/workflows/drift.yml` — Runs `48080458490` et `4808515479`.

## 5. Décision libre — Cloisonnement des dossiers, écriture seule candidat et purge à 30 jours (E6)

### Contexte
Suite à la compromission passée d'une boîte mail agent, les candidats déposent désormais leurs pièces sans compte via un lien unique, tandis que les agents consultent uniquement leurs propres dossiers et que les pièces doivent disparaître 30 jours après décision.

### Options étudiées
- **Option A :** Autoriser le candidat à relire ses pièces sur le lien de dépôt et conserver les fichiers indéfiniment dans un conteneur partagé.
- **Option B :** Rendre le lien candidat (`GET /api/depot/{token}`) strictement en **écriture seule** avec jeton aléatoire 256 bits, vérifier systématiquement la propriété `agent_id` côté serveur (HTTP `403` + log structuré en cas d'IDOR), appliquer une triple purge à `J+30` (API, worker cron quotidien `projet-g8-portelune-purge`, et règle de cycle de vie Azure Blob) et déclencher une alerte Azure Monitor en cas de rafale de requêtes.

### Choix
**Option B** : défense en profondeur applicative, stockage privé chiffré et supervision active dans Azure Log Analytics (`projet-g8-law-portelune`).

### Options écartées et pourquoi
- **Option A écartée :** exposerait les documents d'identité en cas de fuite d'URL candidat et violerait le principe de minimisation des données (**E6**).

### Risque accepté
En l'absence d'un WAF frontal (hors budget de l'abonnement partagé), une attaque distribuée lente sous le seuil de 100 requêtes par 5 minutes n'activerait pas l'alerte métrique ; l'entropie de 256 bits des jetons rend toutefois toute devinette mathématiquement irréalisable.

### Trace (commit ou run)
- Fichiers `app/portelune/api.py`, `app/portelune/worker.py`, `infra/main.tf` — Déploiement `projet-g8-portelune-api` (`48080458490`).
