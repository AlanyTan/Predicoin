"""Core data models for Predicoin PoC."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any


class QuestionState(str, Enum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    SETTLED = "SETTLED"


class ResolutionMode(str, Enum):
    DETERMINISTIC_API = "DETERMINISTIC_API"
    DESIGNATED_JUDGES = "DESIGNATED_JUDGES"
    POPULAR_VOTE = "POPULAR_VOTE"


@dataclass
class AccountState:
    balance: Decimal = Decimal("0")
    locked: Decimal = Decimal("0")
    minted_earned_total: Decimal = Decimal("0")
    minted_earned_reputation: Decimal = Decimal("0")


@dataclass
class ResultCheck:
    check_id: str
    proposer: str
    option_index: int
    bond: Decimal
    source_uri: str = ""
    source_hash: str = ""
    proof: str = ""
    approvers: set[str] = field(default_factory=set)
    rejectors: set[str] = field(default_factory=set)


@dataclass
class Question:
    question_id: str
    creator: str
    options: list[str]
    initial_stake: Decimal
    created_at: int
    metadata: str = ""
    co_askers: dict[str, Decimal] = field(default_factory=dict)
    bets: dict[int, dict[str, Decimal]] = field(default_factory=dict)
    resolution_mode: ResolutionMode = ResolutionMode.DETERMINISTIC_API
    verifier_uri: str = ""
    verifier_hash: str = ""
    verifier_contributors: set[str] = field(default_factory=set)
    designated_judges: set[str] = field(default_factory=set)
    judge_votes: dict[str, int] = field(default_factory=dict)
    judge_bonds: dict[str, Decimal] = field(default_factory=dict)
    judge_comp_votes: dict[str, dict[str, Decimal]] = field(default_factory=dict)
    judge_bond_requirement: Decimal = Decimal("0")
    result_checks: dict[str, ResultCheck] = field(default_factory=dict)
    revealed_option: int | None = None
    result_bets: dict[int, dict[str, Decimal]] = field(default_factory=dict)
    state: QuestionState = QuestionState.OPEN
    winning_option: int | None = None
    consensus_factor: Decimal = Decimal("1")
    consensus_majority_ballot: Decimal = Decimal("0")
    consensus_total_eligible: Decimal = Decimal("0")
    resolved_by: str | None = None
    resolved_proof: str = ""

    def __post_init__(self) -> None:
        for idx in range(len(self.options)):
            self.bets.setdefault(idx, {})
            self.result_bets.setdefault(idx, {})

    def total_stake(self) -> Decimal:
        return self.initial_stake + sum(self.co_askers.values(), Decimal("0"))

    def all_askers(self) -> dict[str, Decimal]:
        askers = {self.creator: self.initial_stake}
        askers.update(self.co_askers)
        return askers

    def total_bets_for_option(self, option_index: int) -> Decimal:
        return sum(self.bets.get(option_index, {}).values(), Decimal("0"))

    def total_bets(self) -> Decimal:
        return sum((self.total_bets_for_option(i) for i in range(len(self.options))), Decimal("0"))

    def unique_bettors(self) -> set[str]:
        users: set[str] = set()
        for by_user in self.bets.values():
            users.update(by_user.keys())
        return users

    def winning_bettors(self) -> set[str]:
        if self.winning_option is None:
            return set()
        return set(self.bets.get(self.winning_option, {}).keys())

    def winning_bets(self) -> dict[str, Decimal]:
        if self.winning_option is None:
            return {}
        return dict(self.bets.get(self.winning_option, {}))

    def wrong_bet_total(self) -> Decimal:
        if self.winning_option is None:
            return Decimal("0")

        total = Decimal("0")
        for option_idx, by_user in self.bets.items():
            if option_idx == self.winning_option:
                continue
            total += sum(by_user.values(), Decimal("0"))
        return total

    def engagement_participants(self) -> set[str]:
        participants = set(self.all_askers().keys())
        participants.update(self.unique_bettors())
        participants.update(self.result_unique_bettors())
        return participants

    def result_unique_bettors(self) -> set[str]:
        users: set[str] = set()
        for by_user in self.result_bets.values():
            users.update(by_user.keys())
        return users

    def winning_result_bets(self) -> dict[str, Decimal]:
        if self.winning_option is None:
            return {}
        return dict(self.result_bets.get(self.winning_option, {}))

    def wrong_result_bet_total(self) -> Decimal:
        if self.winning_option is None:
            return Decimal("0")

        total = Decimal("0")
        for option_idx, by_user in self.result_bets.items():
            if option_idx == self.winning_option:
                continue
            total += sum(by_user.values(), Decimal("0"))
        return total


@dataclass
class Transaction:
    tx_id: str
    tx_type: str
    sender: str
    payload: dict[str, Any]
    timestamp: int


@dataclass
class Block:
    height: int
    prev_hash: str
    timestamp: int
    proposer_id: str
    txs: list[Transaction]
    state_root: str
    tx_root: str
    signature: str = ""

    def header_dict(self) -> dict[str, Any]:
        return {
            "height": self.height,
            "prev_hash": self.prev_hash,
            "timestamp": self.timestamp,
            "proposer_id": self.proposer_id,
            "state_root": self.state_root,
            "tx_root": self.tx_root,
            "signature": self.signature,
        }
