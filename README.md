# Predicoin PoC

A bootstrap implementation of a non-PoW prediction-driven blockchain where minting is tied to minority-correct outcomes.

## Project structure
- `docs/01-foundation.md`: formal foundation
- `docs/02-protocol.md`: protocol spec
- `docs/03-economics.md`: economics formulas
- `src/predicoin/`: PoC implementation

## Quick start
Run deterministic demo:

```bash
PYTHONPATH=src python -m predicoin.main demo
```

Run a node:

```bash
PYTHONPATH=src python -m predicoin.main node \
  --node-id val1 \
  --port 9001 \
  --validators val1,val2 \
  --genesis alice:500,bob:500
```

Run tests:

```bash
PYTHONPATH=src python -m unittest discover -s tests -p 'test_*.py'
```

## Current PoC scope
- deterministic non-PoW proposer schedule
- question staking and co-asking
- bet placement and winner-takes-loser-pool payouts
- minority-win minting with concentration penalty
- low-engagement asker stake penalty
- resolver trust modes:
  - deterministic verifier mode (`DETERMINISTIC_API`) with verifier-contributor asker bonus
  - designated-judge mode (`DESIGNATED_JUDGES`) with wallet-based judge voting
  - popular-vote fallback (`POPULAR_VOTE`) with post-reveal result-bets and reduced mint rate
- judge/source bond slashing (wrong-side bond redistributed to correct-side judges)
- consensus confidence factor scaling mint by judge/source agreement
- designated-judge compensation voting with per-judge capped payouts
- non-transferable minted-earning reputation with wallet-level growth cap
- global mint-earning decay `R^{-s^k}` applied to all mint recipients
- anti-sybil effective identity metric for minority/engagement (`R_id=100`, `k_id=4`)
- minimal TCP gossip for tx/block propagation

## Not implemented yet
- cryptographic signatures and auth
- decentralized oracle/challenge game
- BFT finality
- anti-Sybil identity layer
