# Accès Azure du projet

Ce dépôt a accès à un resource group Azure dédié au projet : `rg-st2dso-projet-groupe-8` (région `francecentral`).
L'accès se fait **uniquement par le pipeline**, sans aucun secret. Le portail Azure est en lecture seule.

## Principe : une identité fédérée, pas un mot de passe

Le pipeline ne stocke ni mot de passe, ni clé, ni jeton Azure. À chaque run :

1. GitHub Actions délivre au job un **jeton OIDC** signé, valable quelques minutes. Ce jeton décrit le contexte du run dans
   son champ `sub` (le « sujet ») : le dépôt, puis la branche, la pull request ou l'environnement GitHub du job.
2. Le job présente ce jeton à Microsoft Entra ID en demandant à agir comme une **identité managée** Azure.
3. Entra ID accepte seulement si le sujet du jeton correspond **exactement** à un sujet déclaré sur cette identité
   (« informations d'identification fédérées »). Sinon la connexion échoue.
4. Le job reçoit alors un jeton d'accès Azure de courte durée, avec les droits de cette identité, et rien de plus.

Aucun développeur ne connaît donc de secret Azure, et un jeton OIDC volé expire en quelques minutes.
Les identifiants ci-dessous (client ID, tenant ID, abonnement) ne sont pas des secrets : seuls, ils ne donnent aucun accès.

## Les deux identités

| Identité | Variable du dépôt | Acceptée pour | Droits |
|---|---|---|---|
| Plan | `AZURE_CLIENT_ID_PLAN` | les jobs sur la branche `main` et les jobs de pull request | **Lecture** du resource group et de l'environnement Container Apps partagé ; lecture et verrou de l'état Terraform |
| Déploiement | `AZURE_CLIENT_ID_DEPLOY` | **uniquement** les jobs qui déclarent l'environnement GitHub `production` | **Contributor** sur le resource group ; attribution de quelques rôles aux identités de l'application (voir plus bas) ; droit de déployer dans l'environnement Container Apps partagé ; état Terraform |

Sujets acceptés, tels que GitHub les écrit dans le jeton :

| Identité | Sujet |
|---|---|
| Plan | `repo:efrei-st2dso@357829345/st2dso-2026-projet-groupe-8@1479551673:ref:refs/heads/main` |
| Plan | `repo:efrei-st2dso@357829345/st2dso-2026-projet-groupe-8@1479551673:pull_request` |
| Déploiement | `repo:efrei-st2dso@357829345/st2dso-2026-projet-groupe-8@1479551673:environment:production` |

Conséquences :

- Un job qui déclare `environment: production` reçoit un jeton dont le sujet est celui de l'environnement, pas de la branche :
  il ne peut se connecter qu'avec l'identité de déploiement.
- L'environnement GitHub `production` **n'existe pas encore** : il est à créer dans *Settings → Environments*, avec le nom
  exact `production`. Les règles qui le protègent (qui peut l'approuver, depuis quelle branche) sont un choix du groupe,
  à défendre pour E1.
- Une pull request ne peut obtenir que l'identité de lecture.

## Variables du dépôt

Déjà définies dans *Settings → Secrets and variables → Actions → Variables* :

| Variable | Contenu |
|---|---|
| `AZURE_CLIENT_ID_PLAN`, `AZURE_CLIENT_ID_DEPLOY` | Identifiants des deux identités |
| `AZURE_TENANT_ID`, `AZURE_SUBSCRIPTION_ID` | Annuaire et abonnement |
| `AZURE_RESOURCE_GROUP`, `AZURE_LOCATION` | Resource group du projet et sa région |
| `AZURE_CONTAINER_APP_ENVIRONMENT_ID` | Environnement Container Apps partagé |
| `TFSTATE_RESOURCE_GROUP`, `TFSTATE_STORAGE_ACCOUNT`, `TFSTATE_CONTAINER` | Emplacement de l'état Terraform |

## Utilisation dans un workflow

Le job qui se connecte doit avoir la permission `id-token: write`, sinon GitHub ne lui délivre pas de jeton OIDC.

```yaml
permissions:
  contents: read
  id-token: write

# ...
      - uses: azure/login@<version épinglée>
        with:
          client-id: ${{ vars.AZURE_CLIENT_ID_PLAN }}     # ou AZURE_CLIENT_ID_DEPLOY dans un job « environment: production »
          tenant-id: ${{ vars.AZURE_TENANT_ID }}
          subscription-id: ${{ vars.AZURE_SUBSCRIPTION_ID }}
```

Avec Terraform, le provider `azurerm` et le backend `azurerm` s'authentifient eux aussi par OIDC :
variables d'environnement `ARM_USE_OIDC=true`, `ARM_CLIENT_ID`, `ARM_TENANT_ID`, `ARM_SUBSCRIPTION_ID`, et,
pour le backend, `use_azuread_auth = true` (l'accès à l'état passe par l'identité, sans clé du compte de stockage).

## Contraintes de l'abonnement

- **Un seul environnement Container Apps** est autorisé sur l'abonnement : `cae-st2dso-partage`, partagé par tous.
  Il se lit (bloc `data` ou identifiant en variable) et ne se crée pas. Les noms d'applications y sont uniques :
  préfixer par `projet-g8-`.
- Les ressources se créent **uniquement** dans `rg-st2dso-projet-groupe-8`. Les autres resource groups sont inaccessibles.
- L'identité de déploiement ne peut attribuer, dans ce resource group, que ces rôles aux identités de l'application :
  Storage Blob Data Contributor, Storage Blob Data Reader, Key Vault Secrets User, Key Vault Crypto User,
  Key Vault Crypto Service Encryption User, AcrPull.
- Le portail Azure est en lecture seule pour les membres du groupe (invitation reçue sur l'adresse `@efrei.net`) :
  toute modification passe par le pipeline.
- Le budget de l'abonnement est commun à tous les groupes : pas de ressource coûteuse (SKU premium, machines virtuelles,
  passerelles, Defender payant). En cas de doute, demander avant de déployer.
