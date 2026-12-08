# Menaces

## Périmètre

Portelune (3 développeurs salariés + 1 prestataire ESN en mission 6 mois, livraisons plusieurs fois par semaine) remplace l'envoi de pièces justificatives par e-mail par un coffre en ligne après la compromission d'une boîte agent.
- **Service :** API FastAPI (`ca-portelune-groupe-8`), dépôt candidat sans compte par lien unique, consultation et décision par l'agent propriétaire, suppression automatique 30 jours après décision, stockage chiffré Azure Blob (`stportelune*`) et secrets dans Azure Key Vault (`kv-portelune-*`).
- **Chaîne de livraison :** dépôt GitHub (`st2dso-2026-projet-groupe-8`), workflows GitHub Actions (`app.yml`, `infra.yml`, `drift.yml`, `cve-watch.yml`), registre GHCR, signatures Cosign/Sigstore et déploiement Terraform par OIDC.

## Menaces retenues

| Menace | Cible (service ou chaîne) | Exigence concernée | Priorité | Contrôle qui la couvre |
| :--- | :--- | :--- | :--- | :--- |
| **M1 — Devinette ou énumération du lien candidat** (*Spoofing / Information Disclosure*) : un attaquant devine l'URL de dépôt sans compte pour lire ou remplacer des pièces. | Service (endpoint candidat) | **E6** | Critique | Jeton aléatoire cryptographique 256 bits (`secrets.token_urlsafe(32)`) et route `GET /api/depot/{token}` en **écriture seule** (aucun document listé ni téléchargeable). |
| **M2 — Accès inter-agents (IDOR) ou rétention excessive** (*Elevation of Privilege / Information Disclosure*) : un agent lit le dossier d'un collègue ou accède aux pièces après 30 jours. | Service (API & stockage) | **E6** | Critique | Vérification systématique `dossier["agent_id"] == agent_id` (sinon HTTP `403` + log `SECURITY_IDOR_ATTEMPT`), purge API à `J+30` + worker quotidien + Lifecycle Azure Blob 30j. |
| **M3 — Poussée directe en production par le prestataire ESN** (*Elevation of Privilege / Tampering*) : mise en production sans relecture par un salarié Portelune. | Chaîne (dépôt Git) | **E1** | Critique | Branche `main` protégée par Pull Request + `.github/CODEOWNERS` exigeant l'approbation d'un salarié Portelune + déploiement restreint à `main`. |
| **M4 — Fuite d'un secret cloud ou applicatif dans Git** (*Information Disclosure*) : commit d'un jeton ou connaissance du secret par un développeur. | Chaîne (dépôt & CI) | **E2** | Critique | Authentification **OIDC** sans secret (GitHub $\leftrightarrow$ Azure et backend Terraform), secret `AGENT_AUTH_SECRET` généré dans **Azure Key Vault** et lu par Managed Identity, scan **Gitleaks** bloquant. |
| **M5 — Substitution d'image ou compromission d'action CI** (*Tampering — Supply Chain*) : écrasement d'un tag `:latest` sur GHCR ou action tierce piégée. | Chaîne (registre & pipeline) | **E3** | Critique | Épinglage des actions par SHA complet (40 car.) et binaires par SHA-256, signature **Cosign** OIDC + attestation **SBOM CycloneDX**, déploiement Terraform par digest immuable `@sha256`. |
| **M6 — Configuration cloud dangereuse ou modification manuelle** (*Information Disclosure / Tampering*) : conteneur Blob public, HTTP autorisé ou *drift* sur le portail Azure. | Chaîne (IaC & plateforme) | **E5** | Élevée | **Checkov** + **Trivy config** + **Conftest (Rego)** bloquants sur `plan.json` avant `apply`, et job planifié quotidien `drift.yml` (`terraform plan -detailed-exitcode`). |
| **M7 — Vulnérabilité critique dans une dépendance ou brute-force** (*Elevation / Denial of Service*) : CVE critique publiée le week-end ou rafale de requêtes sur les liens. | Service & Chaîne | **E4**, **E6** | Élevée | **Dependabot** quotidien + scan **Trivy** toutes les 12 h (`cve-watch.yml`, SLA < 72 h week-end compris) ; limite fichiers 10 Mo + alerte **Azure Monitor** sur pic de requêtes. |
| **M8 — Répudiation des accès aux dossiers** (*Repudiation*) : impossibilité d'auditer qui a consulté ou clôturé un dossier candidat. | Service (exploitation) | **E6** | Moyenne | Logs JSON structurés (`audit_log`) et diagnostics Key Vault centralisés dans **Azure Log Analytics** (rétention 30 jours). |

## Risques résiduels acceptés

- **Métadonnées publiques dans Rekor :** la signature sans clé Cosign enregistre l'identifiant du workflow et le digest dans le journal public Sigstore (acceptable car le dépôt est public et n'héberge aucune donnée personnelle réelle).
- **Brute-force distribué lent :** en l'absence d'un WAF Azure Front Door (hors budget étudiant), l'entropie de 256 bits des jetons et l'alerte Azure Monitor sur rafales de requêtes suffisent à détecter une attaque.
