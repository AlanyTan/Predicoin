"""Deterministic non-PoW blockchain core for Predicoin PoC."""

from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import dataclass, field
from decimal import Decimal, getcontext
from typing import Any

from .economics import SettlementInputs, compute_settlement, q
from .models import AccountState, Block, Question, QuestionState, ResolutionMode, ResultCheck, Transaction
from .params import DEFAULT_PARAMS, ProtocolParams

getcontext().prec = 50
LN2 = Decimal("2").ln()


class ChainError(Exception):
    pass


def _sha256_hex(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _stable_json(data: Any) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"))


def _amount(value: Any) -> Decimal:
    return q(Decimal(str(value)))


def _pow_decimal(base: Decimal, exponent: Decimal) -> Decimal:
    if base <= 0:
        return Decimal("0")
    if exponent == exponent.to_integral_value():
        return base ** int(exponent)
    return (exponent * base.ln()).exp()


def _cube_root(value: Decimal) -> Decimal:
    if value <= 0:
        return Decimal("0")
    return _pow_decimal(value, Decimal("0.3333333333333333333333333333"))


@dataclass
class ChainState:
    accounts: dict[str, AccountState] = field(default_factory=dict)
    questions: dict[str, Question] = field(default_factory=dict)
    treasury: Decimal = Decimal("0")
    total_supply: Decimal = Decimal("0")
    validators: list[str] = field(default_factory=list)

    def ensure_account(self, user: str) -> AccountState:
        if user not in self.accounts:
            self.accounts[user] = AccountState()
        return self.accounts[user]

    def active_wallet_count(self) -> int:
        count = 0
        for account in self.accounts.values():
            if (
                account.balance > 0
                or account.locked > 0
                or account.minted_earned_total > 0
                or account.minted_earned_reputation > 0
            ):
                count += 1
        return max(1, count)

    def reputation_cap(self) -> Decimal:
        if self.total_supply <= 0:
            return Decimal("0")
        denom = _cube_root(Decimal(self.active_wallet_count()))
        if denom <= 0:
            return Decimal("0")
        return q(self.total_supply / denom)

    def reputation_room(self, user: str) -> Decimal:
        cap = self.reputation_cap()
        account = self.ensure_account(user)
        if cap <= account.minted_earned_reputation:
            return Decimal("0")
        return q(cap - account.minted_earned_reputation)

    def faucet(self, user: str, amount: Decimal) -> None:
        if amount <= 0:
            raise ChainError("faucet amount must be positive")
        account = self.ensure_account(user)
        account.balance = q(account.balance + amount)
        self.total_supply = q(self.total_supply + amount)

    def lock(self, user: str, amount: Decimal) -> None:
        if amount <= 0:
            raise ChainError("lock amount must be positive")
        account = self.ensure_account(user)
        if account.balance < amount:
            raise ChainError(f"insufficient balance: {user}")
        account.balance = q(account.balance - amount)
        account.locked = q(account.locked + amount)

    def consume_locked(self, user: str, amount: Decimal) -> None:
        if amount <= 0:
            return
        account = self.ensure_account(user)
        if account.locked < amount:
            raise ChainError(f"insufficient locked amount: {user}")
        account.locked = q(account.locked - amount)

    def credit(self, user: str, amount: Decimal, *, minted: bool = False) -> None:
        if amount <= 0:
            return
        account = self.ensure_account(user)
        account.balance = q(account.balance + amount)
        if minted:
            self.total_supply = q(self.total_supply + amount)
            account.minted_earned_total = q(account.minted_earned_total + amount)
            rep_add = min(amount, self.reputation_room(user))
            if rep_add > 0:
                account.minted_earned_reputation = q(account.minted_earned_reputation + rep_add)


class PredicoinChain:
    def __init__(
        self,
        *,
        validators: list[str],
        genesis_balances: dict[str, Decimal] | None = None,
        params: ProtocolParams = DEFAULT_PARAMS,
    ) -> None:
        if not validators:
            raise ValueError("at least one validator is required")

        self.params = params
        self.state = ChainState(validators=sorted(set(validators)))
        self.blocks: list[Block] = []
        self.mempool: list[Transaction] = []

        for user, amount in (genesis_balances or {}).items():
            self.state.faucet(user, _amount(amount))

        genesis = Block(
            height=0,
            prev_hash="0" * 64,
            timestamp=int(time.time()),
            proposer_id="genesis",
            txs=[],
            state_root=self._state_root(self.state),
            tx_root=self._tx_root([]),
            signature="genesis",
        )
        self.blocks.append(genesis)

    @property
    def tip(self) -> Block:
        return self.blocks[-1]

    @property
    def tip_hash(self) -> str:
        return self.block_hash(self.tip)

    def block_hash(self, block: Block) -> str:
        return _sha256_hex(_stable_json(block.header_dict()))

    def expected_proposer(self, height: int, prev_hash: str | None = None) -> str:
        if height <= 0:
            return "genesis"
        prev = prev_hash or self.tip_hash
        seed_int = int(_sha256_hex(f"{prev}:{height}"), 16)
        return self.state.validators[seed_int % len(self.state.validators)]

    def add_transaction(self, tx: Transaction) -> None:
        if any(t.tx_id == tx.tx_id for t in self.mempool):
            return
        self.mempool.append(tx)

    def propose_block(self, proposer_id: str, max_txs: int = 100) -> Block:
        next_height = self.tip.height + 1
        expected = self.expected_proposer(next_height)
        if proposer_id != expected:
            raise ChainError(f"proposer mismatch: expected {expected}, got {proposer_id}")

        txs = list(self.mempool[:max_txs])
        working_state = copy.deepcopy(self.state)
        self._apply_transactions(working_state, txs)

        block = Block(
            height=next_height,
            prev_hash=self.tip_hash,
            timestamp=int(time.time()),
            proposer_id=proposer_id,
            txs=txs,
            state_root=self._state_root(working_state),
            tx_root=self._tx_root(txs),
            signature="",
        )
        block.signature = _sha256_hex(
            f"{block.proposer_id}:{block.prev_hash}:{block.height}:{block.tx_root}:{block.state_root}"
        )
        return block

    def apply_block(self, block: Block) -> None:
        if block.height != self.tip.height + 1:
            raise ChainError("invalid block height")
        if block.prev_hash != self.tip_hash:
            raise ChainError("prev hash mismatch")
        if block.tx_root != self._tx_root(block.txs):
            raise ChainError("tx root mismatch")

        expected = self.expected_proposer(block.height)
        if block.proposer_id != expected:
            raise ChainError(f"invalid proposer: expected {expected}, got {block.proposer_id}")

        next_state = copy.deepcopy(self.state)
        self._apply_transactions(next_state, block.txs)
        expected_state_root = self._state_root(next_state)

        if block.state_root != expected_state_root:
            raise ChainError("state root mismatch")

        self.state = next_state
        self.blocks.append(block)

        tx_ids = {tx.tx_id for tx in block.txs}
        self.mempool = [tx for tx in self.mempool if tx.tx_id not in tx_ids]

    def produce_and_apply(self, proposer_id: str, max_txs: int = 100) -> Block:
        block = self.propose_block(proposer_id=proposer_id, max_txs=max_txs)
        self.apply_block(block)
        return block

    def _apply_transactions(self, state: ChainState, txs: list[Transaction]) -> None:
        for tx in txs:
            self._apply_transaction(state, tx)

    def _apply_transaction(self, state: ChainState, tx: Transaction) -> None:
        t = tx.tx_type
        if t == "FAUCET":
            amount = _amount(tx.payload["amount"])
            state.faucet(tx.payload["to"], amount)
            return

        if t == "TRANSFER":
            to = tx.payload["to"]
            amount = _amount(tx.payload["amount"])
            state.lock(tx.sender, amount)
            state.consume_locked(tx.sender, amount)
            state.credit(to, amount)
            return

        if t == "CREATE_QUESTION":
            self._create_question(state, tx)
            return

        if t == "CO_ASK":
            self._co_ask(state, tx)
            return

        if t == "PLACE_BET":
            self._place_bet(state, tx)
            return

        if t == "CONTRIBUTE_VERIFIER":
            self._contribute_verifier(state, tx)
            return

        if t == "PROPOSE_RESULT_CHECK":
            self._propose_result_check(state, tx)
            return

        if t == "REVIEW_RESULT_CHECK":
            self._review_result_check(state, tx)
            return

        if t == "VOTE_JUDGE_COMPENSATION":
            self._vote_judge_compensation(state, tx)
            return

        if t == "CAST_JUDGE_VOTE":
            self._cast_judge_vote(state, tx)
            return

        if t == "RESOLVE_QUESTION":
            self._resolve_question(state, tx)
            return

        if t == "PLACE_RESULT_BET":
            self._place_result_bet(state, tx)
            return

        if t == "SETTLE_QUESTION":
            self._settle_question(state, tx)
            return

        raise ChainError(f"unknown tx type: {t}")

    def _create_question(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        if qid in state.questions:
            raise ChainError(f"question exists: {qid}")

        options = list(tx.payload["options"])
        if len(options) < 2:
            raise ChainError("question must have >=2 options")

        raw_mode = str(tx.payload.get("resolution_mode", ResolutionMode.DETERMINISTIC_API.value))
        try:
            resolution_mode = ResolutionMode(raw_mode)
        except ValueError as err:
            raise ChainError(f"invalid resolution mode: {raw_mode}") from err

        designated_judges = set(str(x) for x in tx.payload.get("designated_judges", []))
        if resolution_mode == ResolutionMode.DESIGNATED_JUDGES and not designated_judges:
            raise ChainError("designated_judges mode requires at least one judge wallet")
        judge_bond_requirement = _amount(tx.payload.get("judge_bond", self.params.min_judge_bond))

        stake = _amount(tx.payload["stake"])
        state.lock(tx.sender, stake)

        verifier_uri = str(tx.payload.get("verifier_uri", ""))
        verifier_hash = str(tx.payload.get("verifier_hash", ""))
        verifier_contributors: set[str] = set()
        if resolution_mode == ResolutionMode.DETERMINISTIC_API and (verifier_uri or verifier_hash):
            verifier_contributors.add(tx.sender)

        state.questions[qid] = Question(
            question_id=qid,
            creator=tx.sender,
            options=options,
            initial_stake=stake,
            created_at=tx.timestamp,
            metadata=str(tx.payload.get("metadata", "")),
            resolution_mode=resolution_mode,
            verifier_uri=verifier_uri,
            verifier_hash=verifier_hash,
            verifier_contributors=verifier_contributors,
            designated_judges=designated_judges,
            judge_bond_requirement=judge_bond_requirement,
        )

    def _co_ask(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.state != QuestionState.OPEN:
            raise ChainError("question is not open")

        stake = _amount(tx.payload["stake"])
        state.lock(tx.sender, stake)
        qn.co_askers[tx.sender] = q(qn.co_askers.get(tx.sender, Decimal("0")) + stake)

    def _contribute_verifier(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.state != QuestionState.OPEN:
            raise ChainError("question is not open")
        if qn.resolution_mode != ResolutionMode.DETERMINISTIC_API:
            raise ChainError("verifier contribution is only valid for deterministic mode")

        askers = qn.all_askers()
        if tx.sender not in askers:
            raise ChainError("only askers/co-askers can contribute verifier logic")

        if "source_uri" in tx.payload:
            qn.verifier_uri = str(tx.payload["source_uri"])
        if "source_hash" in tx.payload:
            qn.verifier_hash = str(tx.payload["source_hash"])
        qn.verifier_contributors.add(tx.sender)

    def _propose_result_check(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.resolution_mode != ResolutionMode.DETERMINISTIC_API:
            raise ChainError("result checks are only valid for deterministic mode")
        if qn.state == QuestionState.SETTLED:
            raise ChainError("question already settled")
        if tx.sender not in qn.all_askers():
            raise ChainError("only askers/co-askers can propose result checks")

        check_id = str(tx.payload["check_id"])
        if check_id in qn.result_checks:
            raise ChainError(f"result check already exists: {check_id}")
        if any(chk.proposer == tx.sender for chk in qn.result_checks.values()):
            raise ChainError("each asker/co-asker can propose at most one result check")

        option_idx = int(tx.payload["option_index"])
        if option_idx < 0 or option_idx >= len(qn.options):
            raise ChainError("invalid option index")

        bond = _amount(tx.payload.get("bond", qn.judge_bond_requirement))
        if bond < qn.judge_bond_requirement:
            raise ChainError("result check bond is below question judge bond requirement")
        state.lock(tx.sender, bond)

        check = ResultCheck(
            check_id=check_id,
            proposer=tx.sender,
            option_index=option_idx,
            bond=bond,
            source_uri=str(tx.payload.get("source_uri", "")),
            source_hash=str(tx.payload.get("source_hash", "")),
            proof=str(tx.payload.get("proof", "")),
        )
        if tx.sender in qn.co_askers:
            check.approvers.add(tx.sender)
        qn.result_checks[check_id] = check

    def _review_result_check(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.resolution_mode != ResolutionMode.DETERMINISTIC_API:
            raise ChainError("result check review is only valid for deterministic mode")
        if qn.state == QuestionState.SETTLED:
            raise ChainError("question already settled")
        if tx.sender not in qn.co_askers:
            raise ChainError("only co-askers can approve/reject result checks")

        check_id = str(tx.payload["check_id"])
        check = qn.result_checks.get(check_id)
        if not check:
            raise ChainError(f"result check not found: {check_id}")

        approve = bool(tx.payload.get("approve", True))
        if approve:
            check.approvers.add(tx.sender)
            check.rejectors.discard(tx.sender)
        else:
            check.rejectors.add(tx.sender)
            check.approvers.discard(tx.sender)

    def _vote_judge_compensation(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.resolution_mode != ResolutionMode.DESIGNATED_JUDGES:
            raise ChainError("judge compensation voting is only valid for designated-judge mode")
        if qn.state != QuestionState.OPEN:
            raise ChainError("judge compensation voting is only allowed before settlement")
        if tx.sender not in qn.all_askers():
            raise ChainError("only askers/co-askers can vote judge compensation")

        judge_wallet = str(tx.payload["judge_wallet"])
        if judge_wallet not in qn.designated_judges:
            raise ChainError("judge wallet is not designated for this question")

        amount = _amount(tx.payload["amount"])
        state.lock(tx.sender, amount)

        by_asker = qn.judge_comp_votes.setdefault(judge_wallet, {})
        by_asker[tx.sender] = q(by_asker.get(tx.sender, Decimal("0")) + amount)

    def _cast_judge_vote(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")

        option_idx = int(tx.payload["option_index"])
        if option_idx < 0 or option_idx >= len(qn.options):
            raise ChainError("invalid option index")

        if qn.resolution_mode == ResolutionMode.DESIGNATED_JUDGES:
            if qn.state != QuestionState.OPEN:
                raise ChainError("judge voting is only allowed before settlement")
            if tx.sender not in qn.designated_judges:
                raise ChainError("sender is not a designated judge")
            if tx.sender not in qn.judge_bonds:
                bond = _amount(tx.payload.get("bond", qn.judge_bond_requirement))
                if bond < qn.judge_bond_requirement:
                    raise ChainError("judge bond below question requirement")
                state.lock(tx.sender, bond)
                qn.judge_bonds[tx.sender] = bond
            qn.judge_votes[tx.sender] = option_idx
            return

        if qn.resolution_mode == ResolutionMode.POPULAR_VOTE:
            if qn.state != QuestionState.RESOLVED:
                raise ChainError("asker-pool voting opens only after result reveal")
            if tx.sender not in qn.all_askers():
                raise ChainError("only askers/co-askers can vote in asker pool")
            qn.judge_votes[tx.sender] = option_idx
            return

        raise ChainError("judge voting is not enabled for this resolution mode")

    def _place_bet(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.state != QuestionState.OPEN:
            raise ChainError("question is not open")

        option_idx = int(tx.payload["option_index"])
        if option_idx < 0 or option_idx >= len(qn.options):
            raise ChainError("invalid option index")

        amount = _amount(tx.payload["amount"])
        state.lock(tx.sender, amount)

        by_user = qn.bets.setdefault(option_idx, {})
        by_user[tx.sender] = q(by_user.get(tx.sender, Decimal("0")) + amount)

    def _resolve_question(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.state != QuestionState.OPEN:
            raise ChainError("question cannot be resolved")

        if qn.resolution_mode == ResolutionMode.DESIGNATED_JUDGES:
            raise ChainError("designated-judge mode is resolved by judge vote, not direct resolver input")

        if qn.resolution_mode == ResolutionMode.DETERMINISTIC_API:
            winner = int(tx.payload["winning_option"])
            if winner < 0 or winner >= len(qn.options):
                raise ChainError("invalid winning option")

            payload_verifier_hash = str(tx.payload.get("verifier_hash", qn.verifier_hash))
            if qn.verifier_hash and payload_verifier_hash != qn.verifier_hash:
                raise ChainError("verifier hash mismatch")

            qn.winning_option = winner
            qn.resolved_by = tx.sender
            qn.resolved_proof = str(tx.payload.get("proof", ""))
            qn.state = QuestionState.RESOLVED
            return

        if qn.resolution_mode == ResolutionMode.POPULAR_VOTE:
            revealed = int(tx.payload["revealed_option"])
            if revealed < 0 or revealed >= len(qn.options):
                raise ChainError("invalid revealed option")

            qn.revealed_option = revealed
            qn.resolved_by = tx.sender
            qn.resolved_proof = str(tx.payload.get("proof", ""))
            qn.state = QuestionState.RESOLVED
            return

    def _place_result_bet(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.resolution_mode != ResolutionMode.POPULAR_VOTE:
            raise ChainError("result betting is only valid for popular-vote mode")
        if qn.state != QuestionState.RESOLVED:
            raise ChainError("result betting opens only after result reveal")

        option_idx = int(tx.payload["option_index"])
        if option_idx < 0 or option_idx >= len(qn.options):
            raise ChainError("invalid option index")

        for existing_idx, by_user in qn.result_bets.items():
            if tx.sender in by_user and existing_idx != option_idx:
                raise ChainError("result bettor can only take one option")

        amount = _amount(tx.payload["amount"])
        state.lock(tx.sender, amount)

        by_user = qn.result_bets.setdefault(option_idx, {})
        by_user[tx.sender] = q(by_user.get(tx.sender, Decimal("0")) + amount)

    def _majority_option(self, vote_map: dict[str, int]) -> int | None:
        if not vote_map:
            return None
        counts: dict[int, int] = {}
        for opt in vote_map.values():
            counts[opt] = counts.get(opt, 0) + 1
        max_count = max(counts.values())
        winners = [opt for opt, c in counts.items() if c == max_count]
        if len(winners) != 1:
            return None
        return winners[0]

    def _popular_enthusiast_majority(self, qn: Question) -> tuple[int | None, int, dict[int, int]]:
        votes: dict[str, int] = {}
        for option_idx, by_user in qn.result_bets.items():
            for user in by_user:
                votes[user] = option_idx
        counts: dict[int, int] = {}
        for option_idx in votes.values():
            counts[option_idx] = counts.get(option_idx, 0) + 1
        return self._majority_option(votes), len(votes), counts

    def _consensus_factor(self, majority_ballot: Decimal, total_eligible: Decimal) -> Decimal:
        if total_eligible <= 0 or majority_ballot <= 0:
            return Decimal("0")
        ratio = (Decimal("2") * majority_ballot) / total_eligible
        if ratio <= Decimal("1"):
            return Decimal("0")
        raw = ratio.ln() / LN2
        return q(min(max(raw, Decimal("0")), Decimal("1")))

    def _deterministic_check_weight(self, qn: Question, check: ResultCheck) -> Decimal:
        proposer_stake = qn.all_askers().get(check.proposer, Decimal("0"))
        if proposer_stake <= 0:
            return Decimal("0")
        coasker_count = len(qn.co_askers)
        if coasker_count == 0:
            approval_ratio = Decimal("1")
        else:
            approvals = len(set(qn.co_askers.keys()).intersection(check.approvers))
            approval_ratio = Decimal(approvals) / Decimal(coasker_count)
        return q(proposer_stake * approval_ratio)

    def _prepare_winner_for_settlement(self, qn: Question) -> tuple[dict[str, int], dict[str, Decimal]]:
        qn.consensus_factor = Decimal("1")
        qn.consensus_majority_ballot = Decimal("0")
        qn.consensus_total_eligible = Decimal("0")

        if qn.resolution_mode == ResolutionMode.DETERMINISTIC_API:
            if qn.result_checks:
                option_weights: dict[int, Decimal] = {}
                proposer_votes: dict[str, int] = {}
                proposer_bonds: dict[str, Decimal] = {}
                total_weight = Decimal("0")

                for check in qn.result_checks.values():
                    proposer_votes[check.proposer] = check.option_index
                    proposer_bonds[check.proposer] = check.bond
                    weight = self._deterministic_check_weight(qn, check)
                    if weight <= 0:
                        continue
                    option_weights[check.option_index] = option_weights.get(check.option_index, Decimal("0")) + weight
                    total_weight += weight

                if total_weight <= 0:
                    raise ChainError("deterministic mode has no eligible weighted result checks")

                max_weight = max(option_weights.values())
                winners = [opt for opt, wt in option_weights.items() if wt == max_weight]
                if len(winners) != 1:
                    raise ChainError("deterministic result checks tied; no consensus winner")

                winner = winners[0]
                qn.winning_option = winner
                qn.consensus_majority_ballot = q(max_weight)
                qn.consensus_total_eligible = q(total_weight)
                qn.consensus_factor = self._consensus_factor(qn.consensus_majority_ballot, qn.consensus_total_eligible)
                return proposer_votes, proposer_bonds

            if qn.state != QuestionState.RESOLVED or qn.winning_option is None:
                raise ChainError("deterministic mode requires resolved outcome or eligible result checks")
            qn.consensus_majority_ballot = Decimal("1")
            qn.consensus_total_eligible = Decimal("1")
            qn.consensus_factor = Decimal("1")
            return {}, {}

        if qn.resolution_mode == ResolutionMode.DESIGNATED_JUDGES:
            winner = self._majority_option(qn.judge_votes)
            if winner is None:
                raise ChainError("designated judges have no strict majority winner")
            qn.winning_option = winner
            majority_ballot = Decimal(sum(1 for user in qn.designated_judges if qn.judge_votes.get(user) == winner))
            total_eligible = Decimal(len(qn.designated_judges))
            qn.consensus_majority_ballot = q(majority_ballot)
            qn.consensus_total_eligible = q(total_eligible)
            qn.consensus_factor = self._consensus_factor(qn.consensus_majority_ballot, qn.consensus_total_eligible)
            judge_votes = {u: v for u, v in qn.judge_votes.items() if u in qn.designated_judges}
            judge_bonds = {u: b for u, b in qn.judge_bonds.items() if u in judge_votes}
            return judge_votes, judge_bonds

        if qn.resolution_mode == ResolutionMode.POPULAR_VOTE:
            if qn.state != QuestionState.RESOLVED:
                raise ChainError("popular-vote settlement requires prior result reveal")

            asker_vote_winner = self._majority_option(qn.judge_votes)
            enthusiast_winner, enthusiast_count, enthusiast_counts = self._popular_enthusiast_majority(qn)
            asker_count = len(qn.all_askers())

            if asker_vote_winner is None or enthusiast_winner is None:
                raise ChainError("popular-vote pools must each have a strict majority")
            if asker_vote_winner != enthusiast_winner:
                raise ChainError("popular-vote pools disagree on outcome")
            if enthusiast_count <= asker_count:
                raise ChainError("popular-vote requires enthusiasts to outnumber askers")

            qn.winning_option = asker_vote_winner
            asker_majority = Decimal(sum(1 for _, opt in qn.judge_votes.items() if opt == qn.winning_option))
            enthusiast_majority = Decimal(enthusiast_counts.get(qn.winning_option, 0))
            majority_ballot = asker_majority + enthusiast_majority
            total_eligible = Decimal(asker_count + enthusiast_count)
            qn.consensus_majority_ballot = q(majority_ballot)
            qn.consensus_total_eligible = q(total_eligible)
            qn.consensus_factor = self._consensus_factor(qn.consensus_majority_ballot, qn.consensus_total_eligible)
            return {}, {}

        raise ChainError("unsupported resolution mode")

    def _settle_judge_bonds(
        self,
        state: ChainState,
        winner_option: int,
        judge_votes: dict[str, int],
        judge_bonds: dict[str, Decimal],
    ) -> None:
        if not judge_votes or not judge_bonds:
            return

        total_locked = Decimal("0")
        for user, bond in judge_bonds.items():
            state.consume_locked(user, bond)
            total_locked += bond

        winners: dict[str, Decimal] = {}
        losers_total = Decimal("0")
        for user, vote in judge_votes.items():
            bond = judge_bonds.get(user, Decimal("0"))
            if bond <= 0:
                continue
            if vote == winner_option:
                winners[user] = bond
            else:
                losers_total += bond

        paid = Decimal("0")
        winner_bond_total = sum(winners.values(), Decimal("0"))
        if winner_bond_total > 0:
            for user, own in winners.items():
                payout = own + (losers_total * (own / winner_bond_total))
                state.credit(user, q(payout))
                paid += q(payout)
        else:
            state.treasury = q(state.treasury + losers_total)
            paid += losers_total

        rounding = q(total_locked - paid)
        if rounding > 0:
            state.treasury = q(state.treasury + rounding)

    def _judge_compensation_cap(self, state: ChainState, qn: Question, judge_wallet: str) -> Decimal:
        bond = qn.judge_bonds.get(judge_wallet, Decimal("0"))
        if bond <= 0:
            return Decimal("0")

        total_supply = max(state.total_supply, Decimal("1"))
        stake_share = bond / total_supply

        judge_account = state.ensure_account(judge_wallet)
        rep_cap = state.reputation_cap()
        perf_ratio = Decimal("0")
        if rep_cap > 0:
            perf_ratio = min(max(judge_account.minted_earned_reputation / rep_cap, Decimal("0")), Decimal("1"))

        x = qn.total_stake() * (Decimal("1") + perf_ratio)
        r = max(self.params.judge_comp_decay_base_r, Decimal("1.00000001"))
        k = max(self.params.judge_comp_decay_exponent_k, Decimal("0"))
        decay_power = _pow_decimal(stake_share, k)
        decay = _pow_decimal(r, -decay_power)

        cap = q(x * decay)
        return max(cap, Decimal("0"))

    def _settle_judge_compensation(
        self,
        state: ChainState,
        qn: Question,
        winner_option: int,
        judge_votes: dict[str, int],
    ) -> None:
        if not qn.judge_comp_votes:
            return

        total_locked = Decimal("0")
        per_judge_weight: dict[str, Decimal] = {}
        for judge_wallet, by_asker in qn.judge_comp_votes.items():
            weight = Decimal("0")
            for asker, amount in by_asker.items():
                state.consume_locked(asker, amount)
                total_locked += amount
                weight += amount
            per_judge_weight[judge_wallet] = q(weight)

        correct_weights: dict[str, Decimal] = {}
        for judge_wallet, weight in per_judge_weight.items():
            if weight <= 0:
                continue
            if judge_votes.get(judge_wallet) == winner_option:
                correct_weights[judge_wallet] = weight

        paid = Decimal("0")
        total_weight = sum(correct_weights.values(), Decimal("0"))
        if total_weight > 0 and total_locked > 0:
            for judge_wallet, weight in correct_weights.items():
                raw_payout = total_locked * (weight / total_weight)
                cap = self._judge_compensation_cap(state, qn, judge_wallet)
                payout = q(min(raw_payout, cap))
                state.credit(judge_wallet, payout)
                paid += payout

        remainder = q(total_locked - paid)
        if remainder > 0:
            state.treasury = q(state.treasury + remainder)

    def _settle_question(self, state: ChainState, tx: Transaction) -> None:
        qid = tx.payload["question_id"]
        qn = state.questions.get(qid)
        if not qn:
            raise ChainError(f"question not found: {qid}")
        if qn.state == QuestionState.SETTLED:
            raise ChainError("question already settled")

        judge_votes, judge_bonds = self._prepare_winner_for_settlement(qn)

        default_population = len(state.accounts) + len(state.validators)
        population = int(tx.payload.get("population_snapshot", default_population))

        result = compute_settlement(
            SettlementInputs(
                question=qn,
                population=population,
                circulating_supply=state.total_supply,
                params=self.params,
            )
        )

        total_asker_locked = Decimal("0")
        for user, stake in qn.all_askers().items():
            state.consume_locked(user, stake)
            total_asker_locked += stake

        returned_askers = Decimal("0")
        for user, amount in result.asker_returns.items():
            state.credit(user, amount)
            returned_askers += amount

        asker_rounding = q(total_asker_locked - returned_askers - result.asker_lost_total)
        if asker_rounding > 0:
            state.treasury = q(state.treasury + asker_rounding)

        state.treasury = q(state.treasury + result.asker_lost_total)

        total_bets_locked = Decimal("0")
        for option_idx in range(len(qn.options)):
            for user, amount in qn.bets.get(option_idx, {}).items():
                state.consume_locked(user, amount)
                total_bets_locked += amount

        paid_bettors = Decimal("0")
        for user, payout in result.betting_payouts.items():
            state.credit(user, payout)
            paid_bettors += payout

        bet_rounding = q(total_bets_locked - paid_bettors)
        if bet_rounding > 0:
            state.treasury = q(state.treasury + bet_rounding)

        total_result_bets_locked = Decimal("0")
        for option_idx in range(len(qn.options)):
            for user, amount in qn.result_bets.get(option_idx, {}).items():
                state.consume_locked(user, amount)
                total_result_bets_locked += amount

        paid_result_bettors = Decimal("0")
        for user, payout in result.enthusiast_payouts.items():
            state.credit(user, payout)
            paid_result_bettors += payout

        result_bet_rounding = q(total_result_bets_locked - paid_result_bettors)
        if result_bet_rounding > 0:
            state.treasury = q(state.treasury + result_bet_rounding)

        if qn.winning_option is not None:
            self._settle_judge_bonds(state, qn.winning_option, judge_votes, judge_bonds)
            self._settle_judge_compensation(state, qn, qn.winning_option, judge_votes)

        paid_mint = Decimal("0")
        for user, minted in result.mint_shares.items():
            state.credit(user, minted, minted=True)
            paid_mint += minted

        mint_remainder = q(result.minted_total - paid_mint)
        if mint_remainder > 0:
            state.treasury = q(state.treasury + mint_remainder)
            state.total_supply = q(state.total_supply + mint_remainder)

        qn.state = QuestionState.SETTLED

    def _state_root(self, state: ChainState) -> str:
        accounts = {
            user: {
                "balance": str(a.balance),
                "locked": str(a.locked),
                "minted_earned_total": str(a.minted_earned_total),
                "minted_earned_reputation": str(a.minted_earned_reputation),
            }
            for user, a in sorted(state.accounts.items())
        }
        questions = {}
        for qid, qn in sorted(state.questions.items()):
            questions[qid] = {
                "creator": qn.creator,
                "options": qn.options,
                "initial_stake": str(qn.initial_stake),
                "resolution_mode": qn.resolution_mode.value,
                "verifier_uri": qn.verifier_uri,
                "verifier_hash": qn.verifier_hash,
                "verifier_contributors": sorted(qn.verifier_contributors),
                "designated_judges": sorted(qn.designated_judges),
                "judge_votes": {u: v for u, v in sorted(qn.judge_votes.items())},
                "judge_bonds": {u: str(v) for u, v in sorted(qn.judge_bonds.items())},
                "judge_comp_votes": {
                    judge: {asker: str(amount) for asker, amount in sorted(votes.items())}
                    for judge, votes in sorted(qn.judge_comp_votes.items())
                },
                "judge_bond_requirement": str(qn.judge_bond_requirement),
                "result_checks": {
                    check_id: {
                        "proposer": check.proposer,
                        "option_index": check.option_index,
                        "bond": str(check.bond),
                        "source_uri": check.source_uri,
                        "source_hash": check.source_hash,
                        "proof": check.proof,
                        "approvers": sorted(check.approvers),
                        "rejectors": sorted(check.rejectors),
                    }
                    for check_id, check in sorted(qn.result_checks.items())
                },
                "revealed_option": qn.revealed_option,
                "co_askers": {u: str(v) for u, v in sorted(qn.co_askers.items())},
                "bets": {
                    str(opt): {u: str(v) for u, v in sorted(by_user.items())}
                    for opt, by_user in sorted(qn.bets.items())
                },
                "result_bets": {
                    str(opt): {u: str(v) for u, v in sorted(by_user.items())}
                    for opt, by_user in sorted(qn.result_bets.items())
                },
                "state": qn.state.value,
                "winning_option": qn.winning_option,
                "consensus_factor": str(qn.consensus_factor),
                "consensus_majority_ballot": str(qn.consensus_majority_ballot),
                "consensus_total_eligible": str(qn.consensus_total_eligible),
                "resolved_by": qn.resolved_by,
            }

        payload = {
            "accounts": accounts,
            "questions": questions,
            "treasury": str(state.treasury),
            "total_supply": str(state.total_supply),
            "validators": state.validators,
        }
        return _sha256_hex(_stable_json(payload))

    def _tx_root(self, txs: list[Transaction]) -> str:
        payload = [
            {
                "tx_id": tx.tx_id,
                "tx_type": tx.tx_type,
                "sender": tx.sender,
                "payload": tx.payload,
                "timestamp": tx.timestamp,
            }
            for tx in txs
        ]
        return _sha256_hex(_stable_json(payload))


def tx_from_dict(raw: dict[str, Any]) -> Transaction:
    return Transaction(
        tx_id=str(raw["tx_id"]),
        tx_type=str(raw["tx_type"]),
        sender=str(raw["sender"]),
        payload=dict(raw.get("payload", {})),
        timestamp=int(raw["timestamp"]),
    )


def tx_to_dict(tx: Transaction) -> dict[str, Any]:
    return {
        "tx_id": tx.tx_id,
        "tx_type": tx.tx_type,
        "sender": tx.sender,
        "payload": tx.payload,
        "timestamp": tx.timestamp,
    }


def block_to_dict(block: Block) -> dict[str, Any]:
    return {
        "height": block.height,
        "prev_hash": block.prev_hash,
        "timestamp": block.timestamp,
        "proposer_id": block.proposer_id,
        "txs": [tx_to_dict(tx) for tx in block.txs],
        "state_root": block.state_root,
        "tx_root": block.tx_root,
        "signature": block.signature,
    }


def block_from_dict(raw: dict[str, Any]) -> Block:
    return Block(
        height=int(raw["height"]),
        prev_hash=str(raw["prev_hash"]),
        timestamp=int(raw["timestamp"]),
        proposer_id=str(raw["proposer_id"]),
        txs=[tx_from_dict(tx) for tx in raw.get("txs", [])],
        state_root=str(raw["state_root"]),
        tx_root=str(raw["tx_root"]),
        signature=str(raw.get("signature", "")),
    )
