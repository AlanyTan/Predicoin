# Predicoin Protocol Specification (v0.1 PoC)

## 1. Ledger Model
The chain is an append-only block ledger with deterministic, non-PoW block production.

Each block contains:
- block header: `height`, `prev_hash`, `timestamp`, `proposer_id`, `state_root`, `tx_root`
- ordered transactions
- proposer signature

No hash puzzle or difficulty target is used.

## 2. Non-PoW Block Production
PoC consensus is a deterministic proposer schedule:
- active validators are sorted by validator id,
- proposer for height `h` is chosen by `hash(prev_hash || h) mod N`,
- selected validator proposes and signs block,
- peers accept block if proposer is valid for that height and state transition checks pass.

This is not full BFT finality yet; it is a stable bootstrap consensus for implementation.

## 3. Accounts and Balances
Each account has:
- liquid balance
- locked balance (for open question stakes/bets)

State transition rules prevent spending locked coins.

## 4. Question Lifecycle
Question states:
- `OPEN`
- `RESOLVED` (outcome posted)
- `SETTLED` (payout + mint + penalties applied)

### 4.1 CreateQuestion
Fields:
- `question_id`
- `creator`
- `options[]`
- `stake`
- `resolution_mode` in `{DETERMINISTIC_API, DESIGNATED_JUDGES, POPULAR_VOTE}`
- optional metadata URI/hash
- optional `verifier_spec` (mode = `DETERMINISTIC_API`)
- optional `designated_judges[]` (mode = `DESIGNATED_JUDGES`)
- optional `judge_bond` (minimum bond required per judge source)

Effects:
- lock creator stake,
- initialize question with `OPEN` state.

### 4.2 JoinQuestionAsCoAsker
Fields:
- `question_id`
- `co_asker`
- `stake`

Effects:
- lock co-asker stake,
- add to co-asker set (or increase existing co-asker stake).

### 4.3 PlaceBet
Fields:
- `question_id`
- `bettor`
- `option_index`
- `amount`

Effects:
- lock bettor amount,
- append/update bettor position.

### 4.4 ResolveQuestion
Fields:
- `question_id`
- mode-dependent payload:
  - deterministic mode: `winning_option`, `proof_hash`, `verifier_hash`
  - popular-vote mode: `revealed_option` (opens post-reveal participation)

Effects:
- mark question `RESOLVED` when mode-specific preconditions are met.

### 4.5 SettleQuestion
Deterministically computes:
- engagement threshold check,
- stake return/penalty,
- bet pool redistribution,
- mint amount,
- mint distribution by weighted contribution.

Marks question `SETTLED`.

### 4.6 ContributeVerifier
Fields:
- `question_id`
- `source_uri`
- `source_hash`

Rules:
- only creator or co-askers,
- only for `DETERMINISTIC_API` mode,
- contribution set is stored on-chain and affects mint weight bonus.

### 4.7 ProposeResultCheck
Fields:
- `question_id`
- `check_id`
- `option_index`
- `bond`
- optional `source_uri`, `source_hash`, `proof`

Rules:
- only creator/co-askers,
- only for `DETERMINISTIC_API`,
- one active check per proposer,
- co-askers can later approve/reject each check.

### 4.8 ReviewResultCheck
Fields:
- `question_id`
- `check_id`
- `approve` (bool)

Rules:
- only co-askers,
- only for `DETERMINISTIC_API`,
- approval state affects check voting weight.

### 4.9 CastJudgeVote
Fields:
- `question_id`
- `option_index`
- optional `bond`

Rules:
- for `DESIGNATED_JUDGES`: sender must be in designated judge set.
- for `POPULAR_VOTE`: sender must be an asker (asker-pool vote).
- for `DESIGNATED_JUDGES`: sender bond must satisfy question `judge_bond` requirement.

### 4.10 VoteJudgeCompensation
Fields:
- `question_id`
- `judge_wallet`
- `amount`

Rules:
- only for `DESIGNATED_JUDGES`,
- only askers/co-askers,
- amount is locked as compensation vote weight for that judge.

### 4.11 PlaceResultBet
Fields:
- `question_id`
- `option_index`
- `amount`

Rules:
- only for `POPULAR_VOTE`,
- allowed only after result reveal (`RESOLVED` stage),
- each bettor implicitly casts one enthusiast-pool vote for selected option.

## 5. Mint Distribution Weights
Let:
- initial asker contribution weight factor: `2`
- each co-asker factor: `1`
- each correct bettor factor: `4`

Weighted contribution units:
- initial asker: `2 * stake_a0`
- co-asker `u`: `1 * stake_u`
- correct bettor `u`: `4 * bet_u_on_winner`

Mint pool is split pro-rata by these units.

Additional trust bonuses:
- In `DETERMINISTIC_API` mode, creator/co-askers who contributed verifier code receive doubled asker weight.

Mode multipliers:
- `DETERMINISTIC_API`: `1.0`
- `DESIGNATED_JUDGES`: `1.0`
- `POPULAR_VOTE`: `< 1.0` (governance parameter, reduced minting).

Consensus confidence multiplier:
- mint is additionally scaled by consensus factor `CF` computed from eligible judge/source agreement.

Judge compensation:
- askers/co-askers can allocate compensation-vote coins to judges,
- only correct judges are compensation-eligible,
- per-judge payout is capped by stake-share and judge reputation.

Global minted-reward decay:
- after mint allocation weights are computed, each wallet's mint share is decayed by
  `R^(-(s^k))` using that wallet's mint-earning exposure share `s`,
- default `R=10`, `k=2`.

## 6. Anti-Manipulation Considerations
PoC includes concentration penalty via winner-side bet concentration index (HHI-based).

Future hardening:
- Sybil-resistant identity/stake reputation,
- decentralized oracle and challenge windows,
- full BFT finality gadget,
- slashing for invalid resolve attempts.

## 7. Determinism Requirements
All settlement functions must be pure and deterministic from on-chain state.
Floating-point operations are avoided; exponent/log paths use deterministic decimal arithmetic with fixed precision and quantization.

## 8. Effective Identity Metric
To reduce sybilable wallet-count effects:
- minority and engagement calculations use effective identity mass, not raw account counts,
- for wallet wager `x`: reducer `m(x)=R_id^(-(x^k_id))`, contribution `c(x)=1-m(x)`,
- defaults: `R_id=100`, `k_id=4`.
