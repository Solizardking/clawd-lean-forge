# Forge report: vault

**Overall: SORRY**

target `rust` · template `vault` · generator `mock` · OpenRouter key present: False (qwen/qwen4-35b-a3b)

| stage | verdict | detail |
|---|---|---|
| lean_spec | SORRY | 19 theorems audited, 1 holes; axioms {'propext': 8, 'Classical.choice': 7, 'Quot.sound': 7, 'sorryAx': 1}; prover (none) closed 7/8 |
| cargo_test | PASSED | 3 tests passed |
| sbf_build | PASSED | 18896 B, sha256 58ea69015ec1b4a5… |
| lsc_native | PASSED | forge-native: vectors 9/9 ok |
| semantics | PASSED | 901/2027 instructions (44.4%) inside solanaOS-lean's model |

Tests are evidence, not proof. PROVED means the Lean kernel checked it with only propext, Classical.choice and Quot.sound.
