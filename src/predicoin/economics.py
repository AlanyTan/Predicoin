"""Economic settlement logic for Predicoin PoC."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_DOWN, getcontext
from math import ceil, sqrt

from .models import Question, ResolutionMode
from .params import ProtocolParams


getcontext().prec = 50
COIN_QUANT = Decimal("0.00000001")


def q(value: Decimal) -> Decimal:
    """Quantize to fixed precision for deterministic state updates."""
    return value.quantize(COIN_QUANT, rounding=ROUND_DOWN)


def clamp(value: Decimal, lo: Decimal, hi: Decimal) -> Decimal:
    if value < lo:
        return lo
    if value > hi:
        return hi
    return value


@dataclass
class SettlementResult:
    minted_total: Decimal
    mint_shares: dict[str, Decimal]
    betting_payouts: dict[str, Decimal]
    enthusiast_payouts: dict[str, Decimal]
    asker_returns: dict[str, Decimal]
    asker_lost_total: Decimal
    engagement: Decimal
    threshold: int
    minority_win: bool


@dataclass
class SettlementInputs:
    question: Question
    population: int
    circulating_supply: Decimal
    params: ProtocolParams


def _engagement_threshold(population: int) -> int:
    p = max(1, population)
    return max(1, ceil(sqrt(p) / 100))


def _minority_ratio(num_winners: Decimal, num_bettors: Decimal, num_options: int) -> Decimal:
    if num_bettors <= 0 or num_options == 0:
        return Decimal("1")
    chance = num_bettors / Decimal(num_options)
    if chance == 0:
        return Decimal("1")
    return num_winners / chance


def _pow_decimal(base: Decimal, exponent: Decimal) -> Decimal:
    if base <= 0:
        return Decimal("0")
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def _concentration_multiplier(
    winning_bets: dict[str, Decimal],
    bet_scale: Decimal,
    params: ProtocolParams,
    exponent_c: Decimal,
) -> Decimal:
    contributions = {
        user: _identity_contribution(amount, bet_scale, params)
        for user, amount in winning_bets.items()
        if amount > 0
    }
    contributions = {user: c for user, c in contributions.items() if c > 0}
    w = len(contributions)
    if w <= 1:
        return Decimal("0")

    total = sum(contributions.values(), Decimal("0"))
    if total <= 0:
        return Decimal("0")

    hhi = Decimal("0")
    for amount in contributions.values():
        p_u = amount / total
        hhi += p_u * p_u

    floor = Decimal("1") / Decimal(w)
    denom = Decimal("1") - floor
    if denom <= 0:
        return Decimal("0")

    c_norm = clamp((hhi - floor) / denom, Decimal("0"), Decimal("1"))
    dispersion = Decimal("1") - c_norm
    return clamp(_pow_decimal(dispersion, exponent_c), Decimal("0"), Decimal("1"))


def _build_asker_units(qn: Question) -> dict[str, Decimal]:
    units: dict[str, Decimal] = {}

    creator_unit = Decimal("2") * qn.initial_stake
    if qn.resolution_mode == ResolutionMode.DETERMINISTIC_API and qn.creator in qn.verifier_contributors:
        creator_unit *= Decimal("2")
    units[qn.creator] = units.get(qn.creator, Decimal("0")) + creator_unit

    for user, stake in qn.co_askers.items():
        co_unit = stake
        if qn.resolution_mode == ResolutionMode.DETERMINISTIC_API and user in qn.verifier_contributors:
            co_unit *= Decimal("2")
        units[user] = units.get(user, Decimal("0")) + co_unit

    return units


def _mode_mint_multiplier(qn: Question, params: ProtocolParams) -> Decimal:
    if qn.resolution_mode == ResolutionMode.POPULAR_VOTE:
        return clamp(params.popular_vote_mint_multiplier, Decimal("0"), Decimal("1"))
    return Decimal("1")


def _merge_shares(target: dict[str, Decimal], source: dict[str, Decimal]) -> None:
    for user, amount in source.items():
        target[user] = q(target.get(user, Decimal("0")) + amount)


def _pro_rata_shares(total: Decimal, by_user: dict[str, Decimal]) -> dict[str, Decimal]:
    denom = sum(by_user.values(), Decimal("0"))
    if total <= 0 or denom <= 0:
        return {}
    return {user: q(total * (amount / denom)) for user, amount in by_user.items()}


def _mint_decay_multiplier(exposure: Decimal, circulating_supply: Decimal, params: ProtocolParams) -> Decimal:
    if exposure <= 0 or circulating_supply <= 0:
        return Decimal("1")
    r = max(params.mint_reward_decay_base_r, Decimal("1.00000001"))
    k = max(params.mint_reward_decay_exponent_k, Decimal("0"))
    s = clamp(exposure / circulating_supply, Decimal("0"), Decimal("1"))
    decay_power = _pow_decimal(s, k)
    return _pow_decimal(r, -decay_power)


def _apply_mint_decay(
    shares: dict[str, Decimal],
    exposures: dict[str, Decimal],
    circulating_supply: Decimal,
    params: ProtocolParams,
) -> dict[str, Decimal]:
    decayed: dict[str, Decimal] = {}
    for user, raw_share in shares.items():
        if raw_share <= 0:
            continue
        exposure = exposures.get(user, Decimal("0"))
        multiplier = _mint_decay_multiplier(exposure, circulating_supply, params)
        value = q(raw_share * multiplier)
        if value > 0:
            decayed[user] = value
    return decayed


def _identity_reducer(x_norm: Decimal, params: ProtocolParams) -> Decimal:
    if x_norm <= 0:
        return Decimal("1")
    r = max(params.effective_identity_decay_base_r, Decimal("1.00000001"))
    k = max(params.effective_identity_decay_exponent_k, Decimal("0"))
    x_pow_k = _pow_decimal(x_norm, k)
    return _pow_decimal(r, -x_pow_k)


def _identity_contribution(x: Decimal, scale: Decimal, params: ProtocolParams) -> Decimal:
    if x <= 0:
        return Decimal("0")
    if scale <= 0:
        return Decimal("0")
    x_norm = clamp(x / scale, Decimal("0"), Decimal("1"))
    reducer = _identity_reducer(x_norm, params)
    return clamp(Decimal("1") - reducer, Decimal("0"), Decimal("1"))


def _bet_commitment_by_user(qn: Question) -> dict[str, Decimal]:
    by_user: dict[str, Decimal] = {}
    for option_bets in qn.bets.values():
        for user, amount in option_bets.items():
            by_user[user] = by_user.get(user, Decimal("0")) + amount
    return by_user


def _total_result_bets(qn: Question) -> Decimal:
    total = Decimal("0")
    for option_bets in qn.result_bets.values():
        total += sum(option_bets.values(), Decimal("0"))
    return total


def compute_settlement(inputs: SettlementInputs) -> SettlementResult:
    qn = inputs.question
    params = inputs.params

    population = max(1, inputs.population)
    circulating_supply = max(Decimal("0"), inputs.circulating_supply)
    threshold = _engagement_threshold(population)

    bet_commitment = _bet_commitment_by_user(qn)
    engagement_commitment: dict[str, Decimal] = {}
    for user, stake in qn.all_askers().items():
        engagement_commitment[user] = engagement_commitment.get(user, Decimal("0")) + stake
    for user, amount in bet_commitment.items():
        engagement_commitment[user] = engagement_commitment.get(user, Decimal("0")) + amount
    for option_bets in qn.result_bets.values():
        for user, amount in option_bets.items():
            engagement_commitment[user] = engagement_commitment.get(user, Decimal("0")) + amount

    asker_returns: dict[str, Decimal] = {}
    asker_stakes = qn.all_askers()
    total_asker_stake = qn.total_stake()
    total_bets = sum(bet_commitment.values(), Decimal("0"))
    total_result_bets = _total_result_bets(qn)
    bet_scale = max(Decimal("1"), total_bets)
    engagement_scale = max(Decimal("1"), total_asker_stake + total_bets + total_result_bets)

    engagement = sum(
        (_identity_contribution(amount, engagement_scale, params) for amount in engagement_commitment.values()),
        Decimal("0"),
    )

    if engagement >= Decimal(threshold):
        asker_lost_total = Decimal("0")
        asker_returns = {u: q(stake) for u, stake in asker_stakes.items()}
    else:
        ratio = engagement / Decimal(threshold)
        loss_ratio = _pow_decimal(
            Decimal("1") - clamp(ratio, Decimal("0"), Decimal("1")),
            params.low_engagement_exponent_d,
        )
        asker_lost_total = q(total_asker_stake * loss_ratio)
        total_return = total_asker_stake - asker_lost_total

        if total_asker_stake > 0:
            for user, stake in asker_stakes.items():
                asker_returns[user] = q(total_return * (stake / total_asker_stake))

    betting_payouts: dict[str, Decimal] = {}
    winner_bets = qn.winning_bets()
    x_win = sum(winner_bets.values(), Decimal("0"))
    x_wrong = qn.wrong_bet_total()

    if x_win > 0:
        for user, own in winner_bets.items():
            share = own / x_win
            payout = own + (x_wrong * share)
            betting_payouts[user] = q(payout)

    enthusiast_payouts: dict[str, Decimal] = {}
    winning_result_bets = qn.winning_result_bets()
    y_win = sum(winning_result_bets.values(), Decimal("0"))
    y_wrong = qn.wrong_result_bet_total()

    if qn.resolution_mode == ResolutionMode.POPULAR_VOTE and y_win > 0:
        for user, own in winning_result_bets.items():
            share = own / y_win
            payout = own + (y_wrong * share)
            enthusiast_payouts[user] = q(payout)

    num_options = len(qn.options)
    effective_n = sum((_identity_contribution(amount, bet_scale, params) for amount in bet_commitment.values()), Decimal("0"))
    effective_w = sum((_identity_contribution(amount, bet_scale, params) for amount in winner_bets.values()), Decimal("0"))
    ratio = _minority_ratio(effective_w, effective_n, num_options)
    minority_win = ratio < Decimal("1")

    minted_total = Decimal("0")
    mint_shares: dict[str, Decimal] = {}

    if minority_win:
        rarity = _pow_decimal(clamp(Decimal("1") - ratio, Decimal("0"), Decimal("1")), params.rarity_exponent_k)
        engagement_factor = _pow_decimal(
            clamp(Decimal(engagement) / Decimal(population), Decimal("0"), Decimal("1")),
            params.engagement_exponent_j,
        )
        concentration = _concentration_multiplier(winner_bets, bet_scale, params, params.concentration_exponent_c)
        mode_multiplier = _mode_mint_multiplier(qn, params)
        consensus_multiplier = clamp(qn.consensus_factor, Decimal("0"), Decimal("1"))

        cap_base = x_wrong + total_asker_stake
        raw = cap_base * rarity * engagement_factor
        minted_total = q(clamp(raw * concentration * mode_multiplier * consensus_multiplier, Decimal("0"), cap_base))

        units = _build_asker_units(qn)
        exposures: dict[str, Decimal] = {qn.creator: qn.initial_stake}
        for user, stake in qn.co_askers.items():
            exposures[user] = exposures.get(user, Decimal("0")) + stake
        for user, amount in winner_bets.items():
            units[user] = units.get(user, Decimal("0")) + (Decimal("4") * amount)
            exposures[user] = exposures.get(user, Decimal("0")) + amount

        if qn.resolution_mode == ResolutionMode.POPULAR_VOTE:
            enthusiast_fraction = clamp(params.popular_vote_enthusiast_mint_share, Decimal("0"), Decimal("1"))
            minted_for_enthusiasts = q(minted_total * enthusiast_fraction)
            minted_base = q(minted_total - minted_for_enthusiasts)

            base_shares = _pro_rata_shares(minted_base, units)
            _merge_shares(mint_shares, base_shares)

            if y_win > 0 and minted_for_enthusiasts > 0:
                ent_shares = _pro_rata_shares(minted_for_enthusiasts, winning_result_bets)
                _merge_shares(mint_shares, ent_shares)
                for user, amount in winning_result_bets.items():
                    exposures[user] = exposures.get(user, Decimal("0")) + amount
            elif minted_for_enthusiasts > 0:
                base_reassign = _pro_rata_shares(minted_for_enthusiasts, units)
                _merge_shares(mint_shares, base_reassign)
        else:
            unit_total = sum(units.values(), Decimal("0"))
            if unit_total > 0 and minted_total > 0:
                for user, unit in units.items():
                    mint_shares[user] = q(minted_total * (unit / unit_total))

        mint_shares = _apply_mint_decay(mint_shares, exposures, circulating_supply, params)
        minted_total = q(sum(mint_shares.values(), Decimal("0")))

    return SettlementResult(
        minted_total=q(minted_total),
        mint_shares=mint_shares,
        betting_payouts=betting_payouts,
        enthusiast_payouts=enthusiast_payouts,
        asker_returns=asker_returns,
        asker_lost_total=q(asker_lost_total),
        engagement=engagement,
        threshold=threshold,
        minority_win=minority_win,
    )
