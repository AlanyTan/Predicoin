# Predicoin Foundation (Formal Core)

## 1. Goal
Predicoin is a non-PoW blockchain protocol where coin issuance is linked to **minority-correct prediction** rather than brute-force hashing.

The protocol rewards two behaviors:
- asking high-signal questions with economic skin-in-the-game,
- correctly predicting outcomes that are not obvious to the majority.

## 2. Core Principle
"New knowledge" is approximated by this condition:
- The realized outcome is chosen by fewer participants than expected under blind chance.

For a resolved question with `n` distinct betting participants and `m` options:
- chance baseline winners: `n / m`
- observed winners: `w`
- minority-correct signal exists when `w < n / m`

If `w >= n / m`, no new coins are minted.

In protocol `v0.2`, raw wallet count is replaced by effective identity mass:
- each bettor contributes `c(x) = 1 - m(x)`,
- `m(x) = R^(-x^k)`, with default `R=100`, `k=4`,
- `x` is normalized wager share for that wallet within the question scale.

Then:
- `n` is replaced by `n_eff = sum(c(x_u))`,
- `w` is replaced by `w_eff = sum(c(x_u))` over winning wallets.

## 3. Entities and Sets
For each question `q`:
- `a0`: initial asker (weight multiplier `2x` for mint sharing)
- `A_co`: co-askers (each `1x`)
- `B_i`: bettors on option `i`
- `B_win`: bettors on realized winning option (each `4x` in mint sharing)

Stake and bet values:
- `S0`: initial asker stake
- `S_co`: sum of co-asker stakes
- `S = S0 + S_co`: total question stake
- `X_i`: total coins bet on option `i`
- `X_wrong = sum(X_i for i != winner)`

Participation snapshot values:
- `P`: protocol population snapshot (active users + active agents + active nodes)
- `E_eff`: effective engagement mass (askers + bettors with identity-decayed contributions)

## 4. Engagement Activation
A question is mint-eligible only when engagement threshold is reached:

`E* = max(1, ceil(sqrt(P) / 100))`

- if `E >= E*`: normal settlement path
- if `E < E*`: question is low-engagement; asker stake penalty applies

This threshold can be upgraded by governance, but the baseline protocol keeps the user-proposed `sqrt(P)/100` shape.

## 5. Time Model
Question lifetime is not protocol-enforced.
- A question can remain open indefinitely.
- Resolution occurs only after a valid `ResolveQuestion` event is posted.
- This supports long-horizon questions that gain engagement years later.

## 6. Outcome Economics Invariants
For any settled question:
- Losers lose their full bet.
- Winners split `X_wrong` pro-rata by their winning-side bet size.
- Question stake is returned in full if engagement threshold is met.
- New coin minting occurs only in minority-correct settlements.

## 7. Security Objective
The mint function must penalize concentrated winner-side betting (anti-insider behavior).
- concentrated winning stake from few accounts should reduce new issuance,
- distributed correct prediction by few but balanced participants should produce higher issuance.

## 8. Resolution Trust Model
Question creators must declare one resolution mode at creation time:
- `DETERMINISTIC_API`: open-source verification function and API specification are published on-chain.
- `DESIGNATED_JUDGES`: pre-designated judge wallet set decides the outcome by vote.
- `POPULAR_VOTE`: fallback for hard-to-codify outcomes with reduced minting.

### 8.1 Deterministic Verifier Requirements
For `DETERMINISTIC_API` questions:
- verifier source must be open-source and content-addressed (hash + URI),
- verifier call spec must be deterministic and reproducible from published inputs,
- creator/co-askers may contribute verifier improvements while question is open,
- creator/co-askers who contributed to verifier logic receive a `2x` boost on their asker mint weight.
- final deterministic outcome may aggregate multiple open-source checks with co-asker approvals.

### 8.2 Judge-Based Resolution
For `DESIGNATED_JUDGES` questions:
- judges are fixed by wallet id at question creation,
- outcome is the strict majority option among submitted judge votes,
- ties leave the question unresolved until a valid tie-break policy is triggered by governance.
- judges must post bond; incorrect judges are slashed and their bond is redistributed to correct judges.

### 8.3 Popular-Vote Fallback
For `POPULAR_VOTE` questions:
- a result is first revealed, then a post-reveal participation phase opens,
- two equal-weight decision pools are evaluated: asker pool and result-enthusiast pool,
- finalization requires both pools to agree on the same option,
- finalization additionally requires result-enthusiasts count to be greater than askers count,
- minting is reduced by a mode multiplier relative to deterministic/judge modes.

## 9. Consensus Confidence Factor
Minting confidence is scaled by judge/source agreement:

`CF = max(log2(2 * majority_ballot / total_eligible_judges), 0)`

with clamp to `[0,1]`.

Properties:
- `CF = 1` when 100% of eligible judges/sources agree,
- `CF = 0` when majority is only 50% of eligible judges/sources,
- more dissent implies lower mint.

## 10. Non-Transferable Reputation
Wallets maintain a non-transferable reputation counter from historically earned minted coins.

Reputation constraints:
- reputation is distinct from liquid coin balance and cannot be transferred,
- per-wallet reputation growth cap:
  `R_cap_wallet = total_coins / cbrt(total_active_wallets)`,
- minted rewards beyond this cap remain liquid coins but do not increase reputation until network totals grow.

## 11. Global Mint-Earning Decay
All wallets receiving minted rewards are subject to stake-share decay:

`mint_final = mint_raw * R^(-(s^k))`, with `R=10`, `k=2`.

Where:
- `s` is wallet mint-earning exposure share against circulating supply for that settlement,
- larger proportional exposure gets progressively lower minted reward growth,
- this encourages broad participation and limits outsized influence concentration.
