<h1 align="center">Crust</h1>

<p align="center"><strong>Un langage pour des programmes Solana dont vous pouvez vérifier les règles.</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>Essayez-le dans votre navigateur</strong></a>
  · <a href="#quickstart"><strong>Démarrage rapide</strong></a>
  · <a href="../INDEX.md">Documentation</a>
  · <a href="#benchmarks">Mesures</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>Contribuer</strong></a>
  · <a href="https://crust.trade">Site web</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Crust Bot sur Grok</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="Tableau des bounties Crust en direct : les créneaux ouverts, actifs, acceptés et payés, et les comptes GitHub qui y travaillent. Les mêmes données figurent dans BOUNTIES.md." width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

Écrivez un programme et ses règles dans un seul fichier `.crust`. Crust le compile en sBPF v3 et prouve les règles sur les octets compilés avec le solveur Z3. Chaque résultat est accompagné d'un reçu qui indique ce qui a été vérifié et ce qui ne l'a pas été.

> [!IMPORTANT]
> Crust est une version préliminaire pour développeurs. C'est un logiciel open source sous [Apache 2.0](../../LICENSING.md), y compris pour un usage commercial. Il n'a pas été audité de façon indépendante : ne lui confiez pas encore de fonds réels.

## Voyez-le en action

Une limite de dépenses pour un agent IA. [Ouvrez-la dans Studio](https://studio.crust.trade/#program=agent_budget), prouvez-la, puis cassez une règle :

```crust
account Budget {
    owner: key,
    agent: key,
    limit: u64,
    spent: u64,

    always spent <= limit;
    always owner == old(owner);
}

instruction spend(budget: mut Budget, agent: signer, amount: u64) {
    require agent == budget.agent;
    require amount > 0;
    require amount <= budget.limit - budget.spent;
    budget.spent = budget.spent + amount;
    ensure budget.spent == old(budget.spent) + amount;
}
```

`crust program` prouve chaque `always` et chaque `ensure` pour toutes les entrées possibles, ou vous montre une entrée qui en casse un. Cela fait partie du [programme de démarrage](../../examples/programs/agent_budget.crust).

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## Démarrage rapide

Linux ou macOS, Python 3.10 ou plus récent. Aucun portefeuille ni endpoint RPC n'est nécessaire.

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

Vous obtenez le programme, son IDL et un reçu de preuve. [`install.sh`](../../install.sh) n'installe que pour l'utilisateur actuel et n'utilise jamais sudo. Ajoutez `-s -- --lean` pour les spécifications Lean, ou `-s -- --uninstall` pour le supprimer.

Depuis un clone du dépôt, utilisez `./crust` et installez le solveur vous-même :

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| Étape suivante | Guide |
| --- | --- |
| Nouveau sur Solana | [Commencez ici](https://crust.trade/start), [guide du débutant](../beginners-guide.md), [guide en cinq minutes](../FIVE-MINUTES.md), [démarrage rapide en anglais simple](../../GETTING_STARTED.md) |
| Venant d'une autre chaîne | [Partez de la chaîne que vous connaissez](../COMING-FROM.md) |
| Construire une application | [SDK Python et TypeScript](../../sdk/README.md) |
| Travailler avec un agent IA | [Runbook](../../CRUST.md), [fichier de skill](../../SKILL.md), ou le serveur MCP à `https://crust.trade/mcp` |

## Ce que vous pouvez faire

| Je veux | Commande | Guide |
| --- | --- | --- |
| Écrire un programme Solana et prouver ses règles | `crust program` | [Écrire un programme](../write-a-program.md) |
| Prouver un design en Lean 4 avant de l'écrire | `crust prove`, `crust verify` | [Chaîne d'outils](../crust-toolchain.md) |
| Trouver ou exclure un bug dans une fonction C | `crust prove-c`, `crust verify-c` | [Exemple Crust-C](../../fixtures/crust-c/swap_quote/README.md) |
| Compiler l'une des 14 cibles natives sBPF v3 | `crust compile` | [Langage et cibles](../language.md) |
| Vérifier un `.so` compilé | `crust verify-artifact` | [Vérifier un artefact](../verify-artifact.md) |
| Voir où passent les unités de calcul | `crust cu-report`, `crust bench` | [Rapport CU](../cu-report.md), [bench](../crust-bench.md) |
| Convertir des IDL et générer des clients | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [clients](../client-gen.md) |
| Travailler avec des programmes Rootbit | `crust rootbit-compile`, `rootbit-audit` | [Pont Rootbit](../rootbit-bridge.md) |

`crust program` compile et prouve en une seule étape. Les autres commandes sont séparées : prouver une spécification ne la compile pas, et `crust compile` ne prouve rien.

<details>
<summary><strong>Comment les flux séparés s'articulent</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="Trois flux séparés. Prouver le modèle : spécification, prove, reçu, verify. Construire et vérifier le programme : kernel, compile, verify-artifact, bench. Générer des clients : ABI ou IDL, idl-export, client-gen." width="100%">
  <img src="../assets/readme-hero.svg" alt="La spécification usdc_checkout a 3 obligations sur 3 prouvées au niveau du modèle." width="100%">
</p>

La deuxième image est [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust), une spécification sans programme derrière, vérifiée par Lean.

</details>

## Crust Model Check

Exécutez [Crust Model Check](https://github.com/marketplace/actions/crust-model-check) à chaque pull request. Enregistrez ceci sous `.github/workflows/crust.yml` et faites pointer `spec` vers votre fichier :

```yaml
name: Crust Model Check
on: [pull_request]
permissions:
  contents: read
jobs:
  check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          persist-credentials: false
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - uses: Solizardking/Crust@1ff00474c9c938ec1839e149b9ee8eb79171d806
        id: crust
        with:
          mode: check
          spec: specs/payment.crust
      - run: echo "Evidence = ${{ steps.crust.outputs.fidelity }}"
```

L'exemple épingle l'action à un commit précis. Un `check` réussi rapporte `source-check-only` et n'exécute pas Lean. L'action peut aussi compiler des spécifications et prouver un programme construit. Pour les preuves, installez `z3-solver` et définissez `require-proved: 'true'` ; sans les deux, un succès n'est pas une preuve. Voir [le guide de l'action](../github-action.md).

**Aucun code Crust dans votre projet ?** `mode: receipt` fonctionne dans n'importe quel dépôt Solana. Il enregistre ce que chaque exécution a construit, sans portefeuille, clé ni RPC. [Ajoutez-le en une étape](../build-receipt.md#add-it-to-your-repository).

<a id="what-is-proved"></a>

## Ce qui est prouvé

Une preuve ne couvre que ce qu'elle nomme. Voici les types de preuves présents dans ce dépôt, et où chacun s'arrête.

| Preuve | Ce qu'elle couvre | Ce qu'elle ne couvre pas | Exemple |
| --- | --- | --- | --- |
| **Preuve de programme** | Z3 montre que les octets compilés correspondent à votre source et que chaque règle écrite tient pour toutes les entrées | Les règles non écrites, les unités de calcul, l'environnement d'exécution | [Écrire un programme](../write-a-program.md#what-is-proved) |
| **Preuve de modèle** | Lean 4 vérifie des énoncés sur la spécification | Le programme compilé | [Règlement x402](../x402-settlement.md) : 19 obligations sur 19 |
| **Preuve du sous-ensemble C** | Lean 4 vérifie une fonction C dans le modèle C11 de Crust | Le code machine d'un compilateur C | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md) : trouve un bug de dépassement et prouve le correctif |
| **Vérification de bytecode** | Z3 ne trouve aucune entrée où l'ELF et sa spécification divergent | Unités de calcul, syscalls, CPI, environnement d'exécution | Counter, et [deux opérations financières](../../verify/receipts/finance-proofs.json) plus des opcodes inconnus |
| **Preuve d'un ELF exact** | Lean 4 vérifie un programme de transfert précis de 880 octets | Le chargeur et les règles sBPF qu'il suppose | [Transfert CTC1](../crust-token-native.md) |
| **Mesure locale** | Unités de calcul sur des entrées listées, dans une VM de test | Toute autre entrée, les frais, le comportement sur le réseau réel | [Mesures](#benchmarks) |

Le compilateur lui-même n'est pas vérifié, et rien de tout cela n'est un audit de sécurité.

Pour le voir sur de vrais protocoles, lisez [Les protocoles Solana en Crust](../solana-protocols.md) : Percolator, Raydium, Token-2022 et Metaplex, chacun rejoué à côté du code propre du protocole.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## Mesures

<p align="center">
  <img src="../assets/readme-bench.svg" alt="Unités de calcul moyennes, moins c'est mieux. Transfert de token : Crust 95, Pinocchio 127. Finance : Crust 110.4, Rootbit 139.9. AMM brouillon sur un pool de 500K : Crust 73, Rootbit 121." width="100%">
</p>

Unités de calcul moyennes sur les transferts de token acceptés, sur l'ensemble des cas financiers et sur les swaps d'AMM. Chaque ligne est un programme différent avec son propre jeu de tests : ne comparez pas les lignes entre elles.

| Programme | Crust | Comparé à | Résultat | Preuve |
| --- | ---: | ---: | --- | --- |
| Transfert de token | **95 CU**, 880 B | Pinocchio 0.10.2 : 127 CU, 1,688 B | 147 cas par build | [Méthode](../../benchmarks/ctc1-pinocchio/README.md) |
| 14 opérations financières | **110.4 CU**, 9,952 B | Rootbit 3.5 : 139.9 CU, **8,392 B** | Moyenne plus basse ; 70,267 plus bas, 30,401 égaux, 39,332 plus hauts | [Reçu](../../native/receipts/finance-full-14-op-rematch.json) |
| AMM brouillon, pools de 500K à 5T | **73.0 à 174.0 CU**, 4,744 B | Rootbit v3.5 candidate : 121.0 à 180.2 CU | 771 plus bas, 29 égaux, 0 plus haut | [Reçu](../../native/receipts/draft-amm-802.json) |
| AMM brouillon, les mêmes 800 swaps | **73.0 à 174.0 CU**, 4,744 B | Rattle v0.4.0 : 202.5 à 293.0 CU, 6,904 B | Plus bas sur les 800 swaps | [Reçu](../../native/receipts/draft-amm-same-vm.json) |

Avant de citer un chiffre :

- **Ce sont des mesures locales de programmes individuels,** pas des comparaisons de langages ou de frameworks entiers.
- **Le résultat financier est une moyenne, pas une victoire totale.** Crust est plus bas sur 8 des 14 opérations et à égalité sur une. Rootbit 3.5 est plus bas de 0.2 à 1.5 CU sur les cinq autres et a le plus petit binaire. Voir [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations).
- **Le test de l'AMM a tourné sur un seul client,** LiteSVM 0.13.1. [0sumTX](https://github.com/0sumTX/rootbit-amm-replay) a adapté les AMM de Rattle et Rootbit à ce client, et nos mesures concordent avec les leurs. Le binaire de Rootbit est plus petit : 2,392 octets contre 4,744.

[Résultats par taille de pool](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [Mesures en direct](https://benchmarks.crust.trade)

## Contribuer

Les bounties paient les rejeux indépendants, les revues et la recherche hors ligne. La carte en haut de page est en direct. [La page de contribution](https://bounty.crust.trade/contribute) montre les créneaux ouverts et, une fois connecté avec GitHub, les vôtres. [BOUNTIES.md](../../BOUNTIES.md) est la copie dans ce dépôt, et [l'annuaire des contributeurs](https://crust.trade/contributors.html) relie le travail public de chacun.

1. **Demandez d'abord.** Lisez les conditions sur l'issue de la bounty, puis commentez avec le créneau et votre plan. Certains créneaux demandent aussi d'étoiler et de forker ce dépôt. Attendez qu'un mainteneur vous active. Le travail commencé avant l'activation ne compte pas pour le paiement.
2. **Soumettez vos preuves.** Un mainteneur les examine et publie l'acceptation sur l'issue.
3. **Réclamez.** Les paiements pourront être réclamés quand Crust atteindra 100 bounties acceptés. D'ici là, le travail accepté reste accepté et vous n'avez pas d'adresse à envoyer. Ensuite, envoyez-la en privé via la [page de réclamation](https://bounty.crust.trade/claim). Ne publiez jamais d'adresses de portefeuille, de clés ou de phrases de récupération en public.

Accepté veut dire approuvé, pas payé. Un PR fusionné n'est pas en soi un paiement, et il n'y a pas de séquestre. Les soumissions de la ronde 3 sont dues le **2027-01-06**.

Le code est aussi bienvenu sans bounty : [CONTRIBUTING.md](../../CONTRIBUTING.md) en donne les conditions.

<a id="crust-launchpad"></a>

## Launchpad

[`examples/launchpad/`](../../examples/launchpad/README.md) est une bonding curve expérimentale écrite en Crust. Z3 montre que [103 des 103 règles écrites](../../examples/launchpad/results/proof.json) tiennent sur ses octets compilés. **Elle n'est pas auditée et est strictement NO-GO pour le mainnet.** Ne la financez pas. [launch.crust.trade](https://launch.crust.trade) est réservé au devnet.

[Beat this curve](https://crust.trade/competition) est une compétition ouverte sur les unités de calcul, sur les mêmes 20,000 échanges ([règles et participations](../../examples/launchpad/CHALLENGE.md)). @0sumTX a gagné les rondes 1 et 2. Crust mène la ronde 3, et ses résultats sont gelés pour que chacun puisse les reproduire. Le prochain objectif est un achat sous les 100.

## Déploiement

Les commandes de preuve, de compilation, de vérification et de mesure tournent en local et ne signent ni n'envoient jamais de transaction. `crust solana` est l'exception : il peut créer une paire de clés, demander du SOL de test et déployer sur EdgeNet, Devnet ou Mainnet. Les déploiements sur Mainnet exigent `--confirm-mainnet`. Les cibles natives sont expérimentales et non auditées : ne mettez pas de fonds réels derrière.

<a id="ci-workflows"></a>

## Tests

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

Voir [tests/README.md](../../tests/README.md) pour l'organisation et les dépendances optionnelles, et la [carte du dépôt](../repository-map.md) pour le contenu de chaque dossier. CI exécute aussi des vérifications de [régression financière](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), de [performance native](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml) et de [préparation Solana](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) quand les fichiers concernés changent.

## Sécurité et licence

Signalez les problèmes de sécurité en privé via [SECURITY.md](../../SECURITY.md). Les relecteurs peuvent commencer par le [guide d'audit](../audit-guide.md).

Copyright © 2026 Solana Clawd. Le langage et les outils sont sous [Apache 2.0](../../LICENSES/Apache-2.0.txt). Le nom Crust, le logo, les sites web et le Studio hébergé ne le sont pas. [LICENSING.md](../../LICENSING.md) explique le partage. Crust est indépendant de la Solana Foundation et de Solana Labs.

**Autres langues :** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md). Les traductions peuvent accuser un retard sur cette page.
