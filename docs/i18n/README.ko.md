<p align="center">
  <img src="../assets/readme-hero.svg" alt="Crust. 명세를 작성하고 증거를 확인하세요. usdc_checkout 명세의 의무 3개 중 3개가 모델 수준에서 증명되었습니다." width="100%">
</p>

<p align="center">
  <a href="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/preview-check.yml/badge.svg" alt="Preview checks"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/x402-settlement.yml/badge.svg" alt="x402 settlement"></a>
  <a href="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml"><img src="https://github.com/Solizardking/Crust/actions/workflows/ctc1-developer-preview.yml/badge.svg" alt="CTC1 developer preview"></a>
</p>

<p align="center">
  <a href="#quickstart"><strong>빠른 시작</strong></a>
  · <a href="#what-is-proved">증명된 내용</a>
  · <a href="#benchmarks">벤치마크</a>
  · <a href="../INDEX.md">문서</a>
  · <a href="https://crust.trade">웹사이트</a>
</p>

# Crust

Crust는 규칙을 검사할 수 있는 Solana 프로그램을 위한 언어이자 툴체인입니다. 규칙을 `.crust` 파일에 작성하면 Lean 4가 증명합니다. 이와 별도로, 지원되는 프로그램을 작은 sBPF v3 바이너리로 컴파일하고, 그 바이너리를 검사하고, Rust와 TypeScript 클라이언트를 생성할 수 있습니다.

모든 결과에는 무엇을 검사했고 무엇을 검사하지 않았는지 기록한 영수증이 함께 제공됩니다.

> [!IMPORTANT]
> Crust는 개발자 프리뷰이며 독점 소프트웨어입니다. 평가 목적이라면 누구나 무료로 실행할 수 있습니다. [평가 라이선스](../../EVALUATION-LICENSE.md)(영문)를 참고하세요. 프로덕션 사용, 실제 자금 사용, 재배포에는 서면 허가가 필요합니다.

## 예시

이 결제 규칙에서는 결제가 최종 확정되고, 민트와 가맹점과 참조 번호가 일치하며, 금액이 정확할 때만 주문이 완료됩니다.

```crust
spec usdc_checkout {
  chain solana;
  fn fulfill(finalized: bool, mintOk: bool, merchantOk: bool, referenceOk: bool,
             paid: u64, due: u64) -> bool {
    finalized && mintOk && merchantOk && referenceOk && due > 0 && paid == due
  }
  obligation wrong_mint_denied {
    statement: "∀ (f m r : Bool) (paid due : Nat), fulfill f false m r paid due = false";
    proof: "by intros; simp [fulfill]";
  }
  // two more obligations in chains/demos/usdc_checkout.crust
}
```

```console
$ ./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
wrong_mint_denied: proved via lean-local
quote_match: proved via lean-local
one_usdc_fixture: proved via lean-local
receipt -> /tmp/usdc.json
VERIFIED: 3/3 obligations proved (model-level)
```

<a id="crust-for-solanasvm-developers"></a>

<a id="quickstart"></a>

## 빠른 시작

저장소 루트에서 실행하세요. Python 3.10 이상이 필요합니다. 지갑이나 RPC 엔드포인트는 필요하지 않습니다.

**1. 명세를 검사합니다.** Python 표준 라이브러리만 사용합니다.

```bash
./crust check chains/demos/usdc_checkout.crust
```

**2. 명세를 증명합니다.** [`lean-toolchain`](../../lean-toolchain)에 지정된 Lean 4.36.0을 설치한 다음 실행하세요.

```bash
./crust prove chains/demos/usdc_checkout.crust --out /tmp/usdc.json
./crust verify /tmp/usdc.json
```

**3. 프로그램을 빌드하고 바이트를 검사합니다.** Solana 테스트 VM과 Z3 솔버가 필요합니다.

```bash
python3 -m pip install --only-binary=:all: -r native/requirements-replay.txt
python3 -m pip install z3-solver
./crust compile native/examples/counter.crust --target sbpf-counter --out /tmp/counter.so
./crust verify-artifact /tmp/counter.so --abi counter --spec counter.crust --out /tmp/counter.json
```

**4. 클라이언트를 생성합니다.** Crust ABI, Anchor IDL 또는 Rootbit 매니페스트를 입력으로 사용합니다.

```bash
./crust client-gen sdk/x402-settlement/abi.json --out-dir /tmp/x402-clients
```

[쉬운 영어로 된 빠른 시작](../../GETTING_STARTED.md)과 [AI 에이전트용 안내서](../../CRUST.md)도 있습니다.

## 전체 구성

<p align="center">
  <img src="../assets/readme-lanes.svg" alt="세 가지 독립된 작업 흐름. 모델 증명: 명세, prove, 영수증, verify. 프로그램 빌드와 검사: 커널, compile, verify-artifact, bench. 클라이언트 생성: ABI 또는 IDL, idl-export, client-gen." width="100%">
</p>

이 작업 흐름들은 서로 독립적입니다. 명세를 증명해도 컴파일되지 않고, 프로그램을 컴파일해도 증명되지 않습니다. 네이티브 컴파일은 임의의 Crust 코드가 아니라 [정해진 14가지 프로그램 형태](../language.md)만 받습니다. 목록은 `./crust build --list-targets`로 확인하세요.

| 하고 싶은 일 | 명령 | 안내 |
| --- | --- | --- |
| 명세의 규칙 증명 | `crust prove`, `crust verify` | [툴체인](../crust-toolchain.md) |
| C 함수의 버그를 찾거나 없음을 증명 | `crust prove-c`, `crust verify-c` | [Crust-C 예제](../../fixtures/crust-c/swap_quote/README.md) |
| sBPF v3 프로그램 빌드 | `crust compile` | [언어와 타깃](../language.md) |
| 컴파일된 `.so` 검사 | `crust verify-artifact` | [산출물 검증](../verify-artifact.md) |
| 컴퓨트 유닛 사용처 확인 | `crust cu-report`, `crust bench` | [CU 보고서](../cu-report.md), [bench](../crust-bench.md) |
| IDL 변환과 클라이언트 생성 | `crust idl-import`, `idl-export`, `client-gen` | [IDL](../anchor-idl.md), [클라이언트](../client-gen.md) |
| Rootbit 프로그램 다루기 | `crust rootbit-compile`, `rootbit-audit` | [Rootbit 브리지](../rootbit-bridge.md) |

<a id="what-is-proved"></a>

## 증명된 내용

증명은 그 증명이 명시한 대상에만 적용됩니다. 이 저장소에 있는 증거의 종류와 각각의 한계는 다음과 같습니다.

| 증거 | 다루는 범위 | 다루지 않는 범위 | 예 |
| --- | --- | --- | --- |
| **모델 증명** | Lean 4가 명세에 관한 명제를 검사 | 컴파일된 프로그램 | [x402 정산](../x402-settlement.md): 의무 19개 중 19개 |
| **C 부분집합 증명** | Lean 4가 Crust의 C11 모델에서 C 함수를 검사 | C 컴파일러가 만든 기계어 | [`swap_quote`](../../fixtures/crust-c/swap_quote/README.md): 오버플로 버그를 찾고 수정본을 증명 |
| **바이트코드 검사** | ELF와 명세가 어긋나는 입력을 Z3가 찾지 못함 | 컴퓨트 유닛, 시스템 호출, CPI, 런타임 | Counter, [금융 연산 두 가지](../../verify/receipts/finance-proofs.json), 알 수 없는 오피코드 |
| **특정 ELF 증명** | Lean 4가 특정 880바이트 전송 프로그램을 검사 | 로더, 그리고 증명이 전제하는 sBPF 규칙 | [CTC1 전송](../crust-token-native.md) |
| **로컬 측정** | 테스트 VM에서 명시된 입력의 컴퓨트 유닛 | 그 밖의 입력, 수수료, 실제 네트워크 동작 | [벤치마크](#benchmarks) |

컴파일러 자체는 검증되지 않았으며, 이 가운데 어떤 것도 보안 감사가 아닙니다.

<a id="native-solana-compute"></a>

<a id="benchmarks"></a>

## 벤치마크

<p align="center">
  <img src="../assets/readme-bench.svg" alt="평균 컴퓨트 유닛이며 낮을수록 좋습니다. 토큰 전송: Crust 95, Pinocchio 127. 금융: Crust 110.4, Rootbit 139.9. 500K 풀의 Draft AMM: Crust 73, Rootbit 121." width="100%">
</p>

승인된 토큰 전송, 모든 금융 사례, AMM 스왑의 평균 컴퓨트 유닛입니다. 각 행은 서로 다른 프로그램이고 테스트 세트도 다르므로 행끼리 비교하지 마세요.

| 프로그램 | Crust | 비교 대상 | 결과 | 증거 |
| --- | ---: | ---: | --- | --- |
| 토큰 전송 | **95 CU**, 880 B | Pinocchio 0.10.2: 127 CU, 1,688 B | 빌드마다 147개 사례 | [방법](../../benchmarks/ctc1-pinocchio/README.md) |
| 금융 연산 14가지 | **110.4 CU**, 9,952 B | Rootbit v2.5.0: 237.2 CU, 10,248 B | 140,000개 사례 모두에서 더 낮음 | [영수증](../../native/receipts/finance-full-14-op.json) |
| Draft AMM, 500K~5T 풀 | **73.0~174.0 CU**, 4,744 B | Rootbit v3.5 candidate: 121.0~180.2 CU | 771건 더 낮음, 29건 같음, 0건 더 높음 | [영수증](../../native/receipts/draft-amm-802.json) |

수치를 인용할 때는 다음 한계를 함께 밝혀 주세요.

- **AMM 비교에는 두 가지 VM 버전이 쓰였습니다.** Crust는 solders 0.29.0에서 실행했습니다. Rootbit 수치는 LiteSVM 0.13.1로 측정해 공개된 [0sumTX 데이터 세트](https://github.com/0sumTX/rootbit-amm-replay/blob/443a66affb037ba8a357e188c9227373f999d4f2/results/pool-sizes.csv)에서 가져왔습니다.
- **금융 비교 대상은 이전 버전의 Rootbit입니다.** 이후 버전은 측정하지 않았습니다.
- **토큰 전송은 범위가 좁은 프로그램 하나입니다.** 프레임워크 전체를 비교한 것이 아닙니다.

<details>
<summary><strong>풀 규모별 Draft AMM 결과</strong></summary>

규모마다 스왑이 100회입니다. 2^32 − 1과 2^32에서의 경계 스왑 두 번을 더해 영수증은 총 802회입니다. 이 두 번은 72 CU와 80 CU가 들었고, Rootbit은 둘 다 118입니다.

| 풀(한쪽) | Crust 평균 CU | Rootbit 평균 CU | 더 낮음 / 같음 / 더 높음 |
| --- | ---: | ---: | ---: |
| 500K | 73.00 | 121.00 | 100 / 0 / 0 |
| 5M | 73.00 | 121.00 | 100 / 0 / 0 |
| 50M | 73.00 | 121.00 | 100 / 0 / 0 |
| 500M | 73.00 | 121.00 | 100 / 0 / 0 |
| 5B | 78.04 | 121.00 | 100 / 0 / 0 |
| 50B | 158.35 | 176.25 | 100 / 0 / 0 |
| 500B | 171.01 | 179.37 | 91 / 9 / 0 |
| 5T | 173.95 | 180.16 | 80 / 20 / 0 |

ELF SHA-256: `c30498e7d726846a1e931466e968a7621089cec0ffe44e4b5df8890a5612f56c`. [실행을 재현](../../benchmarks/draft-amm-802/README.md)하거나 `./crust bench draft-amm`으로 저장소의 작은 세트를 다시 실행할 수 있습니다.

</details>

## 저장소 구성

| 경로 | 내용 |
| --- | --- |
| [`crustcli/`](../../crustcli/), [`compiler/`](../../compiler/) | `crust` 명령, 파서, 타입 검사기, sBPF 백엔드 |
| [`chains/`](../../chains/) | Solana, Bitcoin, Ethereum, Zcash, Cardano 명세. Solana를 제외한 네 가지는 모델만 제공 |
| [`native/`](../../native/) | sBPF 예제 소스, Lean 모델, 벤치마크 영수증 |
| [`verify/`](../../verify/) | 바이트코드 검사기 |
| [`crust_c/`](../../crust_c/) | C11 부분집합 분석기와 증명기 |
| [`sdk/`](../../sdk/) | x402 정산과 CTC1 토큰용으로 생성된 클라이언트 |
| [`fixtures/rootbit-abi-1/`](../../fixtures/rootbit-abi-1/) | Rootbit 테스트 픽스처: [v1](../../fixtures/rootbit-abi-1/v1/ABI-SUBSET.md)은 어댑터용, [v2](../../fixtures/rootbit-abi-1/v2/README.md)는 Rootbit 컴파일러가 내보낸 것 |
| [`studio/`](../../studio/), [`editors/vscode/`](../../editors/vscode/README.md) | 로컬 브라우저 편집기와 VS Code 지원 |

다른 체인에서 오셨나요? [이 안내서](../COMING-FROM.md)부터 시작하세요. 나머지는 모두 [문서 색인](../INDEX.md)에 있습니다.

## 배포

증명, 컴파일, 검사, 벤치마크 명령은 로컬에서 실행되며 트랜잭션에 서명하거나 전송하지 않습니다.

`crust solana`는 예외입니다. 키 쌍을 만들고, 테스트용 SOL을 요청하고, 컴파일된 프로그램을 EdgeNet, Devnet 또는 Mainnet에 배포할 수 있습니다. Mainnet 배포에는 `--confirm-mainnet`이 필요합니다. 네이티브 타깃은 실험 단계이며 감사를 받지 않았으므로 실제 자금을 맡기지 마세요.

<a id="ci-workflows"></a>

## 테스트

```bash
python3 -m unittest -q
python3 -m unittest discover -s conformance/tests -p 'check_*.py' -q
```

CI는 [금융 회귀](https://github.com/Solizardking/Crust/actions/workflows/finance-regression.yml), [네이티브 성능](https://github.com/Solizardking/Crust/actions/workflows/native-performance.yml), [Solana 준비 상태](https://github.com/Solizardking/Crust/actions/workflows/solana-readiness.yml) 검사도 실행합니다. 일부는 관련 파일이 바뀔 때만 실행됩니다.

## 의견, 보안, 라이선스

아이디어와 버그 제보는 [issues](https://github.com/Solizardking/Crust/issues)에서 환영합니다. 코드를 기여하려면 먼저 서면 합의가 필요하며, 자세한 내용은 [CONTRIBUTING.md](../../CONTRIBUTING.md)에 있습니다. 보안 문제는 [SECURITY.md](../../SECURITY.md)를 통해 비공개로 알려 주세요.

Copyright © 2026 Solana Clawd. All rights reserved. Crust는 독점 소프트웨어이며, 공개되어 있다고 해서 사용 라이선스가 부여되는 것은 아닙니다. Crust는 Solana Foundation 및 Solana Labs와 독립적입니다.

**다른 언어:** [English](../../README.md) · [Deutsch](../../README.de.md) · [Español](README.es.md) · [Français](README.fr.md) · [中文](README.zh-CN.md) · [日本語](README.ja.md). 이 페이지는 번역본이며 영어판보다 오래되었을 수 있습니다. 내용이 다르면 영어판이 우선합니다.
