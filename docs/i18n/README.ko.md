<h1 align="center">Crust</h1>

<p align="center"><strong>규칙을 검사할 수 있는 Solana 프로그램을 위한 언어.</strong></p>

<p align="center">
  <a href="https://studio.crust.trade/#program=agent_budget"><strong>브라우저에서 사용해 보기</strong></a>
  · <a href="#quickstart"><strong>빠른 시작</strong></a>
  · <a href="../INDEX.md">문서</a>
  · <a href="#benchmarks">벤치마크</a>
  · <a href="https://bounty.crust.trade/contribute"><strong>기여하기</strong></a>
  · <a href="https://crust.trade">웹사이트</a>
  · <a href="https://x.ai/bot/ndRfSS3Jj4l3F8qHm-5KO"><strong>Grok에서 Crust Bot 사용하기</strong></a>
  · <a href="https://discord.gg/GHHR4vXNk">Discord</a>
  · <a href="https://x.com/crustlanguage">X</a>
</p>

<p align="center">
  <a href="https://bounty.crust.trade/contribute"><img src="https://bounty.crust.trade/api/board.svg" alt="실시간 Crust 바운티 보드: 열려 있는 슬롯, 진행 중인 슬롯, 승인된 슬롯, 지급된 슬롯과 담당 GitHub 계정. 같은 데이터가 BOUNTIES.md에도 있습니다." width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

프로그램과 그 규칙을 하나의 `.crust` 파일에 작성하세요. Crust는 이를 sBPF v3로 컴파일하고, 컴파일된 바이트에 대해 Z3 솔버로 규칙을 증명합니다. 모든 결과에는 무엇을 검사했고 무엇을 검사하지 않았는지 기록한 영수증이 함께 제공됩니다.

> [!IMPORTANT]
> Crust는 개발자 프리뷰입니다. [Apache 2.0](../../LICENSING.md)에 따른 오픈 소스이며 상업적으로도 사용할 수 있습니다. 독립적인 감사를 받지 않았으므로 아직 실제 자금에는 사용하지 마세요.

## 작동 모습

AI 에이전트의 지출 한도입니다. [Studio에서 열어](https://studio.crust.trade/#program=agent_budget) 증명해 보고, 그런 다음 규칙을 깨 보세요:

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

`crust program`은 가능한 모든 입력에 대해 모든 `always`와 `ensure`를 증명하거나, 그중 하나를 깨는 입력을 보여 줍니다. 위 코드는 [시작 프로그램](../../examples/programs/agent_budget.crust)의 일부입니다.

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## 빠른 시작

Linux 또는 macOS, Python 3.10 이상이 필요합니다. 지갑도 RPC 엔드포인트도 필요 없습니다.

```bash
curl -fsSL https://crust.trade/install.sh | sh
crust new solana-program --out my_program.crust
crust program my_program.crust --out-dir build
```

프로그램과 그 IDL, 증명 영수증을 얻습니다. [`install.sh`](../../install.sh)는 현재 사용자에게만 설치하고 sudo를 절대 사용하지 않습니다. Lean 명세에는 `-s -- --lean`을, 제거하려면 `-s -- --uninstall`을 추가하세요.

체크아웃에서는 `./crust`를 사용하고 솔버를 직접 설치하세요:

```bash
python3 -m pip install z3-solver==5.5.0
./crust new solana-program --out my_program.crust
./crust program my_program.crust --out-dir build
```

| 다음 단계 | 가이드 |
| --- | --- |
| Solana가 처음이라면 | [여기서 시작](https://crust.trade/start), [초보자 가이드](../beginners-guide.md), [5분 가이드](../FIVE-MINUTES.md), [쉬운 영어 빠른 시작](../../GETTING_STARTED.md) |
| 다른 체인에서 왔다면 | [아는 체인에서 시작하기](../COMING-FROM.md) |
| 앱을 만든다면 | [Python 및 TypeScript SDK](../../sdk/README.md) |
| AI 에이전트와 함께 쓴다면 | [런북](../../CRUST.md), [스킬 파일](../../SKILL.md), 또는 `https://crust.trade/mcp`의 MCP 서버 |

## 할 수 있는 작업

| 하고 싶은 것 | 명령 | 가이드 |
| --- | --- | --- |
| Solana 프로그램을 작성하고 규칙을 증명 | `crust program` | [프로그램 작성](../write-a-program.md) |
| 작성 전에 Lean 4로 설계를 증명 | `crust prove`, `crust verify` | [툴체인](../crust-toolchain.md) |
| C 함수의 버그를 찾거나 없음을 확인 | `crust prove-c`, `crust verify-c` | [Crust-C 예제](../../fixtures/crust-c/swap_quote/README.md) |
| 14개 네이티브 sBPF v3 타깃 중 하나를 빌드 | `crust compile` | [언어와 타깃](../language.md) |
| 컴파일된 `.so` 검사 | `crust verify-artifact` | [아티팩트 검증](../verify-artifact.md) |
| 컴퓨트 유닛이 어디에 쓰이는지 확인 | `crust cu-report`, `crust bench` | [CU 리포트](../cu-report.md), [bench](../crust-bench.md) |
| IDL 변환과 클라이언트 생성 | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [클라이언트](../client-gen.md) |
| Rootbit 프로그램 다루기 | `crust rootbit-compile`, `rootbit-audit` | [Rootbit 브리지](../rootbit-bridge.md) |

`crust program`은 컴파일과 증명을 한 번에 수행합니다. 다른 명령은 분리되어 있습니다. 명세를 증명해도 컴파일되지 않고, `crust compile`은 아무것도 증명하지 않습니다.

<details>
<summary><strong>분리된 워크플로가 어떻게 맞물리는지</strong></summary>

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="세 가지 분리된 워크플로. 모델 증명: 명세, prove, 영수증, verify. 프로그램 빌드와 검사: 커널, compile, verify-artifact, bench. 클라이언트 생성: ABI 또는 IDL, idl-export, client-gen." width="100%">
  <img src="../assets/readme-hero.svg" alt="usdc_checkout 명세의 의무 3개 중 3개가 모델 수준에서 증명되었습니다." width="100%">
</p>

두 번째 그림은 [`usdc_checkout.crust`](../../chains/demos/usdc_checkout.crust)입니다. 뒤에 프로그램이 없는 명세로, Lean이 검사합니다.

</details>

## Crust Model Check

모든 풀 리퀘스트에서 [Crust Model Check](https://github.com/marketplace/actions/crust-model-check)를 실행하세요. 다음을 `.github/workflows/crust.yml`로 저장하고 `spec`에 자신의 파일을 지정하세요:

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

이 예제는 액션을 특정 커밋에 고정합니다. `check`가 성공하면 `source-check-only`라고 보고하며 Lean을 실행하지 않습니다. 이 액션은 명세를 컴파일하고 빌드된 프로그램을 증명할 수도 있습니다. 증명하려면 `z3-solver`를 설치하고 `require-proved: 'true'`를 설정하세요. 둘 다 없으면 통과해도 증명이 아닙니다. [액션 가이드](../github-action.md)를 참고하세요.

**프로젝트에 Crust 코드가 없나요?** `mode: receipt`는 어떤 Solana 저장소에서든 동작합니다. 각 실행이 무엇을 빌드했는지 기록하며 지갑, 키, RPC가 필요 없습니다. [한 단계로 추가하세요](../build-receipt.md#add-it-to-your-repository).

<a id="what-is-proved"></a>

## 증명된 내용

증명은 그 증명이 명시하는 대상만을 다룹니다. 이 저장소에 있는 증거의 종류와 각각이 어디까지인지는 다음과 같습니다.

| 증거 | 다루는 범위 | 다루지 않는 범위 | 예 |
| --- | --- | --- | --- |
| **프로그램 증명** | 컴파일된 바이트가 소스와 일치하고, 작성한 모든 규칙이 모든 입력에서 성립함을 Z3가 보여 줌 | 작성하지 않은 규칙, 컴퓨트 유닛, 런타임 | [프로그램 작성](../write-a-program.md#what-is-proved) |
| **모델 증명** | 명세에 대한 명제를 Lean 4가 검사 | 컴파일된 프로그램 | [x402 정산](../x402-settlement.md): 의무 19개 중 19개 |
| **C 부분집합 증명** | Crust의 C11 모델에서 C 함수를 Lean 4가 검사 | C 컴파일러가 만든 기계어 | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): 오버플로 버그를 찾고 수정을 증명 |
| **바이트코드 검사** | ELF와 명세가 어긋나는 입력을 Z3가 찾지 못함 | 컴퓨트 유닛, 시스템 콜, CPI, 런타임 | Counter, 그리고 [금융 연산 두 가지](../../verify/receipts/finance-proofs.json)와 알 수 없는 옵코드 |
| **특정 ELF 증명** | 특정한 880바이트 전송 프로그램을 Lean 4가 검사 | 로더와 그것이 전제하는 sBPF 규칙 | [CTC1 전송](../crust-token-native.md) |
| **로컬 측정** | 테스트 VM에서 나열된 입력에 대한 컴퓨트 유닛 | 그 외의 입력, 수수료, 실제 네트워크 동작 | [벤치마크](#benchmarks) |

컴파일러 자체는 검증되지 않았고, 이 중 어느 것도 보안 감사가 아닙니다.

실제 프로토콜에서 보려면 [Crust로 본 Solana 프로토콜](../solana-protocols.md)을 읽어 보세요. Percolator, Raydium, Token-2022, Metaplex를 각 프로토콜 자체의 코드와 나란히 재생했습니다.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## 벤치마크

<p align="center">
  <img src="../assets/readme-bench.svg" alt="평균 컴퓨트 유닛, 낮을수록 좋습니다. 토큰 전송: Crust 95, Pinocchio 127. 금융: Crust 110.4, Rootbit 139.9. 500K 풀의 Draft AMM: Crust 73, Rootbit 121." width="100%">
</p>

수락된 토큰 전송, 모든 금융 사례, AMM 스왑에 대한 평균 컴퓨트 유닛입니다. 각 행은 테스트 집합이 서로 다른 별개의 프로그램이므로 행끼리 비교하지 마세요.

| 프로그램 | Crust | 비교 대상 | 결과 | 증거 |
| --- | ---: | ---: | --- | --- |
| 토큰 전송 | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 빌드마다 147개 사례 | [방법](../../benchmarks/ctc1-pinocchio/README.md) |
| 금융 연산 14개 | **110.4 CU**, 9,952 B | Rootbit 3.5: 139.9 CU, **8,392 B** | 평균이 더 낮음. 70,267건 더 낮고, 30,401건 같고, 39,332건 더 높음 | [영수증](../../native/receipts/finance-full-14-op-rematch.json) |
| Draft AMM, 500K~5T 풀 | **73.0~174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0~180.2 CU | 771건 더 낮고, 29건 같고, 0건 더 높음 | [영수증](../../native/receipts/draft-amm-802.json) |
| Draft AMM, 같은 800건 스왑 | **73.0~174.0 CU**, 4,744 B | Rattle v0.4.0: 202.5~293.0 CU, 6,904 B | 800건 모두에서 더 낮음 | [영수증](../../native/receipts/draft-amm-same-vm.json) |

수치를 인용하기 전에:

- **이것은 개별 프로그램의 로컬 측정입니다.** 언어 전체나 프레임워크 전체의 비교가 아닙니다.
- **금융 결과는 평균이며 완승이 아닙니다.** Crust는 14개 연산 중 8개에서 더 낮고 1개에서 같습니다. 나머지 5개에서는 Rootbit 3.5가 0.2~1.5 CU 더 낮고 바이너리도 더 작습니다. [`BENCHMARK.md`](../../BENCHMARK.md#all-14-finance-operations)를 참고하세요.
- **AMM 테스트는 하나의 클라이언트,** LiteSVM 0.13.1에서 실행했습니다. Rattle과 Rootbit의 AMM은 [0sumTX](https://github.com/0sumTX/rootbit-amm-replay)가 이 클라이언트에 맞춘 것이며, 우리 측정값이 그들의 값과 일치합니다. Rootbit의 바이너리가 더 작습니다. 4,744바이트에 대해 2,392바이트입니다.

[풀 크기별 결과](../../benchmarks/draft-amm-802/README.md#results-by-pool-size) · [실시간 벤치마크](https://benchmarks.crust.trade)

## 기여하기

바운티는 독립적인 재생, 리뷰, 오프라인 연구에 대가를 지급합니다. 맨 위의 카드는 실시간입니다. [기여 페이지](https://bounty.crust.trade/contribute)에서는 열려 있는 슬롯을 볼 수 있고, GitHub로 로그인하면 자신의 슬롯도 볼 수 있습니다. [BOUNTIES.md](../../BOUNTIES.md)는 이 저장소 안의 사본이고, [기여자 명부](https://crust.trade/contributors.html)는 모두의 공개 작업을 연결합니다.

1. **먼저 물어보세요.** 바운티 이슈에서 조건을 읽은 뒤, 슬롯과 계획을 댓글로 남기세요. 일부 슬롯은 이 저장소에 스타와 포크도 요청합니다. 메인테이너가 활성화할 때까지 기다리세요. 활성화 전에 시작한 작업은 지급 대상에 포함되지 않습니다.
2. **증거를 제출하세요.** 메인테이너가 검토하고 이슈에 승인 사실을 게시합니다.
3. **청구하세요.** 지급 청구는 승인된 바운티가 100개에 도달하면 열립니다. 그때까지 승인은 그대로 유지되며 주소를 보낼 필요가 없습니다. 열린 뒤에는 [청구 페이지](https://bounty.crust.trade/claim)에서 비공개로 제출하세요. 지갑 주소, 키, 시드 문구를 공개된 곳에 절대 게시하지 마세요.

승인은 인정한다는 뜻이지 지급했다는 뜻이 아닙니다. PR이 병합된 것만으로 지급이 이루어지지 않으며, 에스크로도 없습니다. 라운드 3 제출 마감은 **2027-01-06**입니다.

바운티 없는 코드 기여도 환영합니다. 조건은 [CONTRIBUTING.md](../../CONTRIBUTING.md)에 있습니다.

<a id="crust-launchpad"></a>

## 런치패드

[`examples/launchpad/`](../../examples/launchpad/README.md)는 Crust로 작성한 실험적인 본딩 커브입니다. Z3는 [작성된 규칙 103개 중 103개](../../examples/launchpad/results/proof.json)가 컴파일된 바이트에서 성립함을 보여 줍니다. **감사를 받지 않았으며 메인넷에서는 엄격히 NO-GO입니다.** 자금을 넣지 마세요. [launch.crust.trade](https://launch.crust.trade)는 데브넷 전용입니다.

[Beat this curve](https://crust.trade/competition)는 같은 20,000건의 거래를 대상으로 컴퓨트 유닛을 겨루는 공개 경쟁입니다([규칙과 참가작](../../examples/launchpad/CHALLENGE.md)). @0sumTX가 라운드 1과 2에서 우승했습니다. Crust가 라운드 3을 이끌고 있으며, 누구나 재생할 수 있도록 결과가 고정되어 있습니다. 다음 목표는 100 미만의 구매입니다.

## 배포

증명, 컴파일, 검사, 측정 명령은 로컬에서 실행되며 트랜잭션에 서명하거나 전송하지 않습니다. `crust solana`는 예외입니다. 키페어를 만들고, 테스트 SOL을 요청하고, EdgeNet, Devnet, Mainnet에 배포할 수 있습니다. Mainnet 배포에는 `--confirm-mainnet`이 필요합니다. 네이티브 타깃은 실험적이고 감사를 받지 않았으므로 실제 자금을 맡기지 마세요.

<a id="ci-workflows"></a>

## 테스트

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

구조와 선택적 의존성은 [tests/README.md](../../tests/README.md)를, 각 폴더에 무엇이 있는지는 [저장소 지도](../repository-map.md)를 참고하세요. CI는 관련 파일이 바뀔 때 [금융 회귀](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [네이티브 성능](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml), [Solana 준비 상태](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) 검사도 실행합니다.

## 보안 및 라이선스

보안 문제는 [SECURITY.md](../../SECURITY.md)를 통해 비공개로 신고하세요. 리뷰어는 [감사 가이드](../audit-guide.md)부터 시작할 수 있습니다.

Copyright © 2026 Solana Clawd. 언어와 도구는 [Apache 2.0](../../LICENSES/Apache-2.0.txt) 라이선스입니다. Crust 이름, 로고, 웹사이트, 호스팅되는 Studio는 그렇지 않습니다. [LICENSING.md](../../LICENSING.md)가 그 구분을 설명합니다. Crust는 Solana Foundation 및 Solana Labs와 독립적입니다.

**다른 언어:** [English](../../README.md) · [Deutsch](README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md). 번역은 이 페이지보다 뒤처질 수 있습니다.
