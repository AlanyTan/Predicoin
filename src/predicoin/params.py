"""Governance parameters for economic settlement."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class ProtocolParams:
    rarity_exponent_k: Decimal = Decimal("2")
    engagement_exponent_j: Decimal = Decimal("1")
    concentration_exponent_c: Decimal = Decimal("1")
    low_engagement_exponent_d: Decimal = Decimal("1")
    effective_identity_decay_base_r: Decimal = Decimal("100")
    effective_identity_decay_exponent_k: Decimal = Decimal("4")
    popular_vote_mint_multiplier: Decimal = Decimal("0.5")
    popular_vote_enthusiast_mint_share: Decimal = Decimal("0.1")
    min_judge_bond: Decimal = Decimal("1")
    mint_reward_decay_base_r: Decimal = Decimal("10")
    mint_reward_decay_exponent_k: Decimal = Decimal("2")
    judge_comp_decay_base_r: Decimal = Decimal("10")
    judge_comp_decay_exponent_k: Decimal = Decimal("2")


DEFAULT_PARAMS = ProtocolParams()
