# Chaîne DevSecOps

## Architecture de l'infrastructure en production

Image de l'architecture au format PNG ou SVG, déposée dans `docs/projet/`.

![Architecture de l'infrastructure en production](architecture.svg)

- **URL de production :** `https://projet-g8-portelune-api.wonderfulcliff-67725120.francecentral.azurecontainerapps.io`
- **Resource Group :** `rg-st2dso-projet-groupe-8` (`francecentral`)
- **Ressources déployées :** `projet-g8-portelune-api`, `projet-g8-portelune-purge`, `kv-portelune-khc0jz`, `stportelunekhc0jz`, `projet-g8-id-portelune`, `projet-g8-law-portelune`, `alerte-pic-requetes-portelune`.

## Chaîne, du commit à l'exploitation

### Contrôles

| Contrôle | Étape | Ce qu'il détecte | Bloque, alerte ou périodique | Pourquoi |
| :--- | :--- | :--- | :--- | :--- |
| **CODEOWNERS & Protection `main`** | Pull Request / Merge | Modification non relue par un salarié Portelune ou contournement par le prestataire ESN (**E1**). | **Bloque** | Sépare la contribution (ESN) de la validation et de la mise en production (salariés). |
| **Tests unitaires sécurité (`pytest`)** | CI App (`app.yml`) | Régression sur l'isolation inter-agents (IDOR), lecture sur lien candidat ou rétention > 30 jours (**E6**). | **Bloque** | Garantit le cloisonnement des pièces justificatives avant toute construction d'image. |
| **Vérification utilisateur non-root** | CI App (`app.yml`) | Conteneur s'exécutant sous `root` (UID 0). | **Bloque** | Réduit l'impact d'une compromission applicative dans le conteneur. |
| **Gitleaks** | CI App (`app.yml`) | Clé API, jeton ou mot de passe commité dans l'historique Git (**E2**). | **Bloque** | Empêche toute fuite accidentelle d'identifiant dans le dépôt public. |
| **Trivy Image & SBOM CycloneDX** | CI App (`app.yml`) | Vulnérabilités `CRITICAL`/`HIGH` corrigibles dans l'image Docker et inventaire des composants (**E3**, **E4**). | **Bloque** | Empêche la publication d'une image vulnérable et assure la traçabilité logicielle. |
| **Signature & Attestation Cosign** | CI App / Infra | Image non signée par le workflow `app.yml@refs/heads/main` ou altérée sur GHCR (**E3**). | **Bloque** | Garantit que seule une image issue de notre pipeline validé peut être déployée par digest `@sha256`. |
| **OIDC Plan / Deploy & Environnement `production`** | CI Infra (`infra.yml`) | Tentative de déploiement depuis une PR ou usage d'identifiants statiques (**E1**, **E2**). | **Bloque** | Principe de moindre privilège : lecture seule sur PR, déploiement restreint à `main` et `production`. |
| **Checkov & Trivy Config** | CI Infra (`infra.yml`) | Mauvaises pratiques IaC Terraform (chiffrement, réseau, diagnostics). | **Alerte** (informatif) | Fournit une visibilité continue sur la posture de sécurité de l'infrastructure. |
| **Conftest (Rego)** | CI Infra (`infra.yml`) | Conteneur Blob public, TLS < 1.2, HTTP autorisé ou Key Vault sans purge protection (**E5**). | **Bloque** | Applique nos invariants de sécurité obligatoires sur le plan Terraform (`plan.json`) avant `apply`. |
| **Détection de dérive (`drift.yml`)** | Exploitation (cron 06h UTC) | Modification manuelle effectuée sur Azure hors pipeline Terraform (**E5**). | **Périodique** (alerte échec) | Détecte tout écart (`terraform plan -detailed-exitcode = 2`) entre Git et la production. |
| **Dependabot & Veille CVE (`cve-watch.yml`)** | Exploitation (quotidien / 12h) | Nouvelle CVE critique publiée après déploiement, y compris le week-end (**E4**). | **Périodique** (PR + alerte) | Permet d'identifier et corriger une CVE critique en moins de 72 heures. |
| **Logs d'audit & Alerte Azure Monitor** | Exploitation (temps réel) | Tentatives d'accès inter-agents (IDOR), accès Key Vault ou rafale > 100 requêtes / 5 min (**E6**). | **Alerte** | Détecte une tentative de brute-force sur les liens candidats ou un comportement anormal. |

### Résultats

| Résultat | Contrôle | Corrigé ou accepté | Justification | Lien |
| :--- | :--- | :--- | :--- | :--- |
| Échec initial `pytest` (`ModuleNotFoundError: No module named 'portelune'`) et permission cache dans le conteneur non-root | CI App (`pytest`) | **Corrigé** | Ajout de `ENV PYTHONPATH=/app` dans `app/Dockerfile` et redirection du cache pytest vers `/tmp/pytest_cache` pour respecter l'exécution non-root (`appuser`). | Commit `6ab1006` |
| Refus d'accès `403 AuthorizationFailed` lors de `terraform init` sur le compte de stockage d'état partagé | CI Infra (`terraform init`) | **Corrigé** | Activation de `use_azuread_auth = true` dans `infra/backend.tf` pour authentifier l'accès au conteneur `tfstate-projet-groupe-8` via OIDC sans lire les clés du compte partagé. | Commit `0aba69e` |
| Refus de connexion Azure OIDC (`AADSTS700213`) tant que les deux identités `PLAN` et `DEPLOY` n'étaient pas séparées | CI Infra (`azure/login`) | **Corrigé** | Séparation du pipeline en deux jobs : `plan` avec `AZURE_CLIENT_ID_PLAN` (lecture) et `deploy` avec `AZURE_CLIENT_ID_DEPLOY` restreint à `environment: production` sur `main`. | Run `48080458490` (`infra #3`) |
| Refus `403` sur le plan de données Key Vault lors de `drift #1` avec `AZURE_CLIENT_ID_PLAN` | CI Drift (`drift.yml`) | **Corrigé** | Exclusion du secret Key Vault (`-exclude=azurerm_key_vault_secret.agent_auth`) lors du `plan` de dérive pour contrôler toutes les ressources ARM Azure sans élargir les droits de l'identité lecture seule. | Run `4808515479` (`drift #1`) |
| Ouverture automatique de 10 Pull Requests de mise à jour de dépendances (`fastapi`, `azure-storage-blob`, `python:3.15.2-slim`, actions) | Dependabot (`dependabot.yml`) | **En cours / Traité** | Preuve du fonctionnement de la veille continue (**E4**) : les PR applicatives passent automatiquement les tests de sécurité avant validation par un salarié. | Onglet Pull Requests (`#2` à `#12`) |
| Déploiement complet de la pile Portelune (17 ressources Azure, signature Cosign et SBOM vérifiés par digest) | CI App & Infra (`main`) | **Validé** | L'API `projet-g8-portelune-api`, le Key Vault `kv-portelune-khc0jz` et le stockage privé `stportelunekhc0jz` sont opérationnels en production. | Run `48080458490` (`infra #3`) |
