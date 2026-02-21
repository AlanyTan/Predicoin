# Predicoin Economics and Settlement Formulae (v0.1 PoC)

## 1. Inputs
For a resolved question:
- `m`: number of options
- `n_eff`: effective betting identity mass
- `w_eff`: effective winning identity mass
- `E_eff`: effective engagement mass
- `P`: active protocol population snapshot
- `S`: total asker stake (`initial + co-askers`)
- `X_wrong`: total coins bet on non-winning options
- `X_win`: total coins bet on winning option
- `mode`: resolution mode in `{DETERMINISTIC_API, DESIGNATED_JUDGES, POPULAR_VOTE}`

Additional popular-vote inputs:
- `Y_i`: post-reveal result-enthusiast bet on option `i`
- `Y_win`: enthusiast bet on final winning option
- `Y_wrong`: enthusiast bet on non-winning options
- `V_ask`: asker pool vote counts by option
- `V_ent`: enthusiast pool vote counts by option

Parameters (governance-tunable):
- `k >= 1`: rarity exponent
- `j >= 0`: engagement exponent
- `c >= 1`: concentration penalty exponent
- `d >= 1`: low-engagement stake penalty exponent
- `mu_pop in (0,1]`: popular-vote mint multiplier
- `rho_ent in [0,1]`: minted-coin share reserved for correct result-enthusiasts
- `b_min > 0`: minimum judge bond per judge source
- `R_m >= 1`: global mint-reward decay base (default `10`)
- `k_m >= 0`: global mint-reward decay exponent (default `2`)
- `R_id >= 1`: effective identity decay base (default `100`)
- `k_id >= 0`: effective identity decay exponent (default `4`)

## 2. Chance Baseline and Minority Signal
For wallet wager amount `x_u` with question betting scale `Q_bet = max(1, sum_all_bets)`:
- normalized share `x_u_norm = clamp(x_u / Q_bet, 0, 1)`
- reducer `m_u = R_id^(-(x_u_norm^k_id))`
- effective identity contribution `c_u = 1 - m_u`

Effective chance baseline winners:
`w_chance_eff = n_eff / m`

Minority correctness ratio:
`r = w_eff / w_chance_eff`

Minority-win condition:
`r < 1`

Rarity factor:
`R = clamp(1 - r, 0, 1)^k`

## 3. Engagement Factor
`G = clamp(E_eff / P, 0, 1)^j`

If `P = 0`, define `G = 0`.

## 4. Base Mint Cap
User-proposed cap shape:
`cap_base = X_wrong + S`

Raw mint:
`M_raw = cap_base * R * G`

`M_raw` is clamped to `[0, cap_base]`.

## 5. Winner Concentration Penalty (Anti-Insider)
Winner effective shares:
`p_u = c_u / sum(c_u on winning side)`

Herfindahl-Hirschman Index:
`HHI = sum(p_u^2)`

Normalized concentration score for `w >= 2`:
`C_norm = clamp((HHI - 1/w) / (1 - 1/w), 0, 1)`

Dispersion multiplier:
`D = (1 - C_norm)^c`

For `w = 1`, set `D = 0` (max concentration penalty).

Final minted amount:
`M = M_raw * D * mu_mode * CF`

where:
- `mu_mode = 1` for `DETERMINISTIC_API` and `DESIGNATED_JUDGES`,
- `mu_mode = mu_pop` for `POPULAR_VOTE`.

Consensus factor:
`CF = clamp(max(log2(2 * B_maj / B_total), 0), 0, 1)`

where:
- `B_maj`: majority ballot weight for winning option,
- `B_total`: total eligible judge/source ballot weight.

Interpretation:
- concentrated correct-side capital lowers mint,
- balanced correct-side participation preserves mint.

## 6. Majority-Win Rule
If `r >= 1`:
- `M = 0`
- asker stake is returned (if engagement threshold met)
- winners still receive loser bet pool `X_wrong` pro-rata.

## 7. Betting Pool Distribution
Loser bets are fully forfeited.

Each winning bettor `u` receives:
`payout_u = own_bet_u + X_wrong * (own_bet_u / X_win)`

## 8. Question Stake Distribution
Engagement threshold:
`E* = max(1, ceil(sqrt(P) / 100))`

If `E >= E*`:
- all asker stake returned in full.

If `E < E*`:
- stake loss ratio:
  `L = clamp(1 - E / E*, 0, 1)^d`
- lost stake:
  `S_lost = S * L`
- returned stake:
  `S_return = S - S_lost`
- `S_lost` goes to protocol treasury/operations pool.

## 9. Mint Distribution
Mint recipients:
- initial asker (`2x` weight)
- co-askers (`1x` each)
- correct bettors (`4x` each)

Weight units:
- initial asker: `2 * stake`
- co-asker `u`: `1 * stake_u`
- correct bettor `u`: `4 * bet_u_on_winner`

Deterministic verifier contribution bonus:
- if creator/co-asker contributed verifier logic, double their asker weight unit.

Let total units be `U_total`; each participant gets:
`mint_share_u = M * (U_u / U_total)`

If `U_total = 0`, no mint is distributed and `M` is burned (or sent to treasury by governance rule).

Global mint decay per recipient:
- define per-wallet mint-earning exposure `E_u` for the settled question
  (asker stake + winning bet + winning post-reveal bet parts used for mint eligibility),
- define `s_u = clamp(E_u / T, 0, 1)` where `T` is circulating supply.
- decayed minted share:
  `mint_share_u_final = mint_share_u * R_m^(-(s_u^k_m))`

Final minted total distributed:
`M_final = sum(mint_share_u_final)`, with `M_final <= M`.

## 10. Popular-Vote Resolution and Distribution
`POPULAR_VOTE` settlement is valid only if all hold:
- `argmax(V_ask) = argmax(V_ent)` (both pools agree),
- `sum(V_ent) > sum(V_ask)` (enthusiasts outnumber askers),
- tie in either pool means unresolved.

Post-reveal enthusiast pool payout:
- losers lose full post-reveal wager,
- each correct enthusiast `u` receives:
  `enth_payout_u = own_y_u + Y_wrong * (own_y_u / Y_win)`

Mint split in popular-vote mode:
- `M_ent = rho_ent * M` distributed among correct enthusiasts by post-reveal stake share,
- `M_base = (1 - rho_ent) * M` distributed by standard mint weights,
- choose small `rho_ent` (e.g. `0.05` to `0.15`) to keep enthusiast mint share limited.

## 11. Judge Bonds and Slashing
Each eligible judge/source posts bond `>= b_min`.

Settlement:
- incorrect judges/sources lose full bond,
- correct judges/sources receive:
  `bond_payout_u = own_bond_u + B_wrong * (own_bond_u / B_right_total)`

where:
- `B_wrong`: total incorrect-side bond,
- `B_right_total`: total correct-side bond.

If `B_right_total = 0`, `B_wrong` is sent to treasury.

Deterministic check weight:
for check proposer `p`:
`W_check_p = stake_p * (num_approving_coaskers_p / total_coaskers)`

`W_check_p` contributes to deterministic-source voting, and therefore to `B_maj/B_total` in `CF`.

## 12. Judge Compensation Votes and Reputation-Capped Payout
For `DESIGNATED_JUDGES`, askers/co-askers lock compensation coins as judge weight votes.

Let:
- `C_total`: total compensation coins locked for this question,
- `C_j`: compensation vote weight allocated to judge `j`,
- `S_j`: judge bond posted by `j`,
- `T`: circulating coin supply,
- `Stake_total`: total asker stake on this question.

Base stake-share term:
`s_j = S_j / T`

Performance term from non-transferable mint history:
- per-wallet reputation counter: `R_j = historical minted coin earning (capped, non-transferable)`,
- dynamic reputation cap:
  `R_cap = T / cbrt(total_wallet_count)`,
- normalized performance:
  `P_j = clamp(R_j / R_cap, 0, 1)`.

Per-judge compensation cap:
- define `x_j = Stake_total * (1 + P_j)`,
- define `R = 10` and `k = 2` (governance-tunable),
- cap function:
  `Cap_j = x_j * R^(-(s_j^k))`

Compensation distribution:
- only judges whose vote equals final winning option are eligible,
- eligible judges split `C_total` by compensation weights `C_j`,
- each eligible payout is clamped by `Cap_j`,
- residual goes to treasury.
