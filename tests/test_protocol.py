from __future__ import annotations

import time
import uuid
import unittest
from decimal import Decimal

from predicoin.blockchain import ChainError, PredicoinChain
from predicoin.models import Transaction
from predicoin.params import ProtocolParams


def tx(sender: str, tx_type: str, payload: dict) -> Transaction:
    return Transaction(
        tx_id=f"{sender}-{uuid.uuid4().hex[:8]}",
        tx_type=tx_type,
        sender=sender,
        payload=payload,
        timestamp=int(time.time()),
    )


class PredicoinProtocolTest(unittest.TestCase):
    def test_minority_win_mints_new_coins(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("500"),
                "coasker": Decimal("200"),
                "w1": Decimal("100"),
                "w2": Decimal("100"),
                "l1": Decimal("100"),
                "l2": Decimal("100"),
                "l3": Decimal("100"),
                "l4": Decimal("100"),
                "l5": Decimal("100"),
            },
        )
        start_supply = chain.state.total_supply

        transactions = [
            tx("asker", "CREATE_QUESTION", {"question_id": "q1", "options": ["A", "B", "C"], "stake": "50"}),
            tx("coasker", "CO_ASK", {"question_id": "q1", "stake": "10"}),
            tx("w1", "PLACE_BET", {"question_id": "q1", "option_index": 0, "amount": "10"}),
            tx("w2", "PLACE_BET", {"question_id": "q1", "option_index": 0, "amount": "10"}),
            tx("l1", "PLACE_BET", {"question_id": "q1", "option_index": 1, "amount": "10"}),
            tx("l2", "PLACE_BET", {"question_id": "q1", "option_index": 1, "amount": "10"}),
            tx("l3", "PLACE_BET", {"question_id": "q1", "option_index": 1, "amount": "10"}),
            tx("l4", "PLACE_BET", {"question_id": "q1", "option_index": 2, "amount": "10"}),
            tx("l5", "PLACE_BET", {"question_id": "q1", "option_index": 2, "amount": "10"}),
            tx("oracle", "RESOLVE_QUESTION", {"question_id": "q1", "winning_option": 0}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q1", "population_snapshot": 100}),
        ]

        for item in transactions:
            chain.add_transaction(item)

        chain.produce_and_apply("val1")

        self.assertGreater(chain.state.total_supply, start_supply)

    def test_majority_win_mints_zero(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("200"),
                "a": Decimal("100"),
                "b": Decimal("100"),
                "c": Decimal("100"),
                "d": Decimal("100"),
            },
        )
        start_supply = chain.state.total_supply

        transactions = [
            tx("asker", "CREATE_QUESTION", {"question_id": "q2", "options": ["YES", "NO"], "stake": "20"}),
            tx("a", "PLACE_BET", {"question_id": "q2", "option_index": 0, "amount": "10"}),
            tx("b", "PLACE_BET", {"question_id": "q2", "option_index": 0, "amount": "10"}),
            tx("c", "PLACE_BET", {"question_id": "q2", "option_index": 1, "amount": "10"}),
            tx("d", "PLACE_BET", {"question_id": "q2", "option_index": 1, "amount": "10"}),
            tx("oracle", "RESOLVE_QUESTION", {"question_id": "q2", "winning_option": 0}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q2", "population_snapshot": 100}),
        ]

        for item in transactions:
            chain.add_transaction(item)

        chain.produce_and_apply("val1")

        self.assertEqual(chain.state.total_supply, start_supply)

    def test_low_engagement_penalty_moves_stake_to_treasury(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={"asker": Decimal("200")},
        )

        transactions = [
            tx("asker", "CREATE_QUESTION", {"question_id": "q3", "options": ["Y", "N"], "stake": "100"}),
            tx("oracle", "RESOLVE_QUESTION", {"question_id": "q3", "winning_option": 0}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q3", "population_snapshot": 100000000}),
        ]

        for item in transactions:
            chain.add_transaction(item)

        chain.produce_and_apply("val1")

        self.assertGreater(chain.state.treasury, Decimal("0"))

    def test_designated_judges_determine_outcome(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("300"),
                "w1": Decimal("100"),
                "w2": Decimal("100"),
                "l1": Decimal("100"),
                "j1": Decimal("20"),
                "j2": Decimal("20"),
                "j3": Decimal("20"),
            },
        )

        transactions = [
            tx(
                "asker",
                "CREATE_QUESTION",
                {
                    "question_id": "q-judge",
                    "options": ["A", "B"],
                    "stake": "50",
                    "resolution_mode": "DESIGNATED_JUDGES",
                    "designated_judges": ["j1", "j2", "j3"],
                    "judge_bond": "10",
                },
            ),
            tx("w1", "PLACE_BET", {"question_id": "q-judge", "option_index": 1, "amount": "10"}),
            tx("w2", "PLACE_BET", {"question_id": "q-judge", "option_index": 1, "amount": "10"}),
            tx("l1", "PLACE_BET", {"question_id": "q-judge", "option_index": 0, "amount": "10"}),
            tx("j1", "CAST_JUDGE_VOTE", {"question_id": "q-judge", "option_index": 1}),
            tx("j2", "CAST_JUDGE_VOTE", {"question_id": "q-judge", "option_index": 1}),
            tx("j3", "CAST_JUDGE_VOTE", {"question_id": "q-judge", "option_index": 0}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q-judge", "population_snapshot": 100}),
        ]

        for item in transactions:
            chain.add_transaction(item)

        chain.produce_and_apply("val1")
        qn = chain.state.questions["q-judge"]
        self.assertEqual(qn.winning_option, 1)
        self.assertEqual(qn.state.value, "SETTLED")
        self.assertEqual(chain.state.accounts["j1"].balance, Decimal("25.00000000"))
        self.assertEqual(chain.state.accounts["j2"].balance, Decimal("25.00000000"))
        self.assertEqual(chain.state.accounts["j3"].balance, Decimal("10.00000000"))

    def test_popular_vote_requires_enthusiasts_outnumber_askers(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("300"),
                "co": Decimal("300"),
                "w1": Decimal("100"),
                "l1": Decimal("100"),
                "e1": Decimal("100"),
                "e2": Decimal("100"),
            },
        )

        transactions = [
            tx(
                "asker",
                "CREATE_QUESTION",
                {
                    "question_id": "q-pop",
                    "options": ["A", "B", "C"],
                    "stake": "50",
                    "resolution_mode": "POPULAR_VOTE",
                },
            ),
            tx("co", "CO_ASK", {"question_id": "q-pop", "stake": "10"}),
            tx("w1", "PLACE_BET", {"question_id": "q-pop", "option_index": 0, "amount": "10"}),
            tx("l1", "PLACE_BET", {"question_id": "q-pop", "option_index": 1, "amount": "10"}),
            tx("oracle", "RESOLVE_QUESTION", {"question_id": "q-pop", "revealed_option": 0}),
            tx("asker", "CAST_JUDGE_VOTE", {"question_id": "q-pop", "option_index": 0}),
            tx("co", "CAST_JUDGE_VOTE", {"question_id": "q-pop", "option_index": 0}),
            tx("e1", "PLACE_RESULT_BET", {"question_id": "q-pop", "option_index": 0, "amount": "5"}),
            tx("e2", "PLACE_RESULT_BET", {"question_id": "q-pop", "option_index": 0, "amount": "5"}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q-pop", "population_snapshot": 100}),
        ]

        for item in transactions:
            chain.add_transaction(item)

        with self.assertRaises(ChainError):
            chain.produce_and_apply("val1")

    def test_verifier_contributor_gets_weight_bonus(self) -> None:
        def run_case(with_bonus: bool) -> Decimal:
            local = PredicoinChain(
                validators=["val1"],
                genesis_balances={
                    "asker": Decimal("500"),
                    "co": Decimal("500"),
                    "w1": Decimal("100"),
                    "w2": Decimal("100"),
                    "l1": Decimal("100"),
                    "l2": Decimal("100"),
                    "l3": Decimal("100"),
                    "l4": Decimal("100"),
                    "l5": Decimal("100"),
                },
            )
            txs = [
                tx(
                    "asker",
                    "CREATE_QUESTION",
                    {
                        "question_id": "q-det",
                        "options": ["A", "B", "C"],
                        "stake": "40",
                        "resolution_mode": "DETERMINISTIC_API",
                        "verifier_hash": "hash-v1",
                        "verifier_uri": "https://example.com/v1",
                    },
                ),
                tx("co", "CO_ASK", {"question_id": "q-det", "stake": "40"}),
                tx("w1", "PLACE_BET", {"question_id": "q-det", "option_index": 0, "amount": "10"}),
                tx("w2", "PLACE_BET", {"question_id": "q-det", "option_index": 0, "amount": "10"}),
                tx("l1", "PLACE_BET", {"question_id": "q-det", "option_index": 1, "amount": "10"}),
                tx("l2", "PLACE_BET", {"question_id": "q-det", "option_index": 1, "amount": "10"}),
                tx("l3", "PLACE_BET", {"question_id": "q-det", "option_index": 1, "amount": "10"}),
                tx("l4", "PLACE_BET", {"question_id": "q-det", "option_index": 2, "amount": "10"}),
                tx("l5", "PLACE_BET", {"question_id": "q-det", "option_index": 2, "amount": "10"}),
            ]
            if with_bonus:
                txs.append(
                    tx(
                        "co",
                        "CONTRIBUTE_VERIFIER",
                        {"question_id": "q-det", "source_uri": "https://example.com/v2", "source_hash": "hash-v2"},
                    )
                )
            txs.extend(
                [
                    tx("oracle", "RESOLVE_QUESTION", {"question_id": "q-det", "winning_option": 0, "verifier_hash": "hash-v2" if with_bonus else "hash-v1"}),
                    tx("asker", "SETTLE_QUESTION", {"question_id": "q-det", "population_snapshot": 100}),
                ]
            )

            for item in txs:
                local.add_transaction(item)
            local.produce_and_apply("val1")
            return local.state.accounts["co"].balance

        balance_without_bonus = run_case(False)
        balance_with_bonus = run_case(True)
        self.assertGreater(balance_with_bonus, balance_without_bonus)

    def test_consensus_factor_zero_when_majority_only_half(self) -> None:
        def run_case(votes: list[tuple[str, int]]) -> Decimal:
            chain = PredicoinChain(
                validators=["val1"],
                genesis_balances={
                    "asker": Decimal("500"),
                    "w1": Decimal("100"),
                    "w2": Decimal("100"),
                    "l1": Decimal("100"),
                    "l2": Decimal("100"),
                    "l3": Decimal("100"),
                    "l4": Decimal("100"),
                    "l5": Decimal("100"),
                    "j1": Decimal("10"),
                    "j2": Decimal("10"),
                    "j3": Decimal("10"),
                    "j4": Decimal("10"),
                },
            )
            start_supply = chain.state.total_supply
            txs = [
                tx(
                    "asker",
                    "CREATE_QUESTION",
                    {
                        "question_id": "q-cf",
                        "options": ["A", "B", "C"],
                        "stake": "50",
                        "resolution_mode": "DESIGNATED_JUDGES",
                        "designated_judges": ["j1", "j2", "j3", "j4"],
                        "judge_bond": "1",
                    },
                ),
                tx("w1", "PLACE_BET", {"question_id": "q-cf", "option_index": 0, "amount": "10"}),
                tx("w2", "PLACE_BET", {"question_id": "q-cf", "option_index": 0, "amount": "10"}),
                tx("l1", "PLACE_BET", {"question_id": "q-cf", "option_index": 1, "amount": "10"}),
                tx("l2", "PLACE_BET", {"question_id": "q-cf", "option_index": 1, "amount": "10"}),
                tx("l3", "PLACE_BET", {"question_id": "q-cf", "option_index": 1, "amount": "10"}),
                tx("l4", "PLACE_BET", {"question_id": "q-cf", "option_index": 2, "amount": "10"}),
                tx("l5", "PLACE_BET", {"question_id": "q-cf", "option_index": 2, "amount": "10"}),
            ]
            for judge, opt in votes:
                txs.append(tx(judge, "CAST_JUDGE_VOTE", {"question_id": "q-cf", "option_index": opt}))
            txs.append(tx("asker", "SETTLE_QUESTION", {"question_id": "q-cf", "population_snapshot": 100}))
            for item in txs:
                chain.add_transaction(item)
            chain.produce_and_apply("val1")
            return chain.state.total_supply - start_supply

        minted_full_consensus = run_case([("j1", 0), ("j2", 0), ("j3", 0), ("j4", 0)])
        minted_half_majority = run_case([("j1", 0), ("j2", 0), ("j3", 1)])
        self.assertGreater(minted_full_consensus, Decimal("0"))
        self.assertEqual(minted_half_majority, Decimal("0E-8"))

    def test_deterministic_check_weight_uses_coasker_approvals(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("500"),
                "co1": Decimal("200"),
                "co2": Decimal("200"),
                "w1": Decimal("100"),
                "w2": Decimal("100"),
                "l1": Decimal("100"),
                "l2": Decimal("100"),
                "l3": Decimal("100"),
                "l4": Decimal("100"),
                "l5": Decimal("100"),
            },
        )

        txs = [
            tx(
                "asker",
                "CREATE_QUESTION",
                {
                    "question_id": "q-det-check",
                    "options": ["A", "B", "C"],
                    "stake": "60",
                    "resolution_mode": "DETERMINISTIC_API",
                    "judge_bond": "5",
                },
            ),
            tx("co1", "CO_ASK", {"question_id": "q-det-check", "stake": "20"}),
            tx("co2", "CO_ASK", {"question_id": "q-det-check", "stake": "20"}),
            tx("w1", "PLACE_BET", {"question_id": "q-det-check", "option_index": 0, "amount": "10"}),
            tx("w2", "PLACE_BET", {"question_id": "q-det-check", "option_index": 0, "amount": "10"}),
            tx("l1", "PLACE_BET", {"question_id": "q-det-check", "option_index": 1, "amount": "10"}),
            tx("l2", "PLACE_BET", {"question_id": "q-det-check", "option_index": 1, "amount": "10"}),
            tx("l3", "PLACE_BET", {"question_id": "q-det-check", "option_index": 1, "amount": "10"}),
            tx("l4", "PLACE_BET", {"question_id": "q-det-check", "option_index": 2, "amount": "10"}),
            tx("l5", "PLACE_BET", {"question_id": "q-det-check", "option_index": 2, "amount": "10"}),
            tx(
                "asker",
                "PROPOSE_RESULT_CHECK",
                {
                    "question_id": "q-det-check",
                    "check_id": "c1",
                    "option_index": 0,
                    "bond": "5",
                    "source_uri": "https://api.example/s1",
                },
            ),
            tx(
                "co1",
                "PROPOSE_RESULT_CHECK",
                {
                    "question_id": "q-det-check",
                    "check_id": "c2",
                    "option_index": 1,
                    "bond": "5",
                    "source_uri": "https://api.example/s2",
                },
            ),
            tx("co1", "REVIEW_RESULT_CHECK", {"question_id": "q-det-check", "check_id": "c1", "approve": True}),
            tx("co2", "REVIEW_RESULT_CHECK", {"question_id": "q-det-check", "check_id": "c1", "approve": True}),
            tx("co2", "REVIEW_RESULT_CHECK", {"question_id": "q-det-check", "check_id": "c2", "approve": False}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q-det-check", "population_snapshot": 100}),
        ]

        for item in txs:
            chain.add_transaction(item)
        chain.produce_and_apply("val1")

        qn = chain.state.questions["q-det-check"]
        self.assertEqual(qn.winning_option, 0)
        self.assertGreater(qn.consensus_factor, Decimal("0"))
        self.assertLess(qn.consensus_factor, Decimal("1"))
        self.assertLess(chain.state.accounts["co1"].balance, chain.state.accounts["co2"].balance)

    def test_designated_judge_compensation_is_capped(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("150"),
                "co": Decimal("120"),
                "j1": Decimal("60"),
                "j2": Decimal("60"),
                "j3": Decimal("60"),
                "w1": Decimal("100"),
                "w2": Decimal("100"),
                "l1": Decimal("100"),
            },
        )

        txs = [
            tx(
                "asker",
                "CREATE_QUESTION",
                {
                    "question_id": "q-comp-cap",
                    "options": ["A", "B"],
                    "stake": "5",
                    "resolution_mode": "DESIGNATED_JUDGES",
                    "designated_judges": ["j1", "j2", "j3"],
                    "judge_bond": "30",
                },
            ),
            tx("co", "CO_ASK", {"question_id": "q-comp-cap", "stake": "5"}),
            tx("w1", "PLACE_BET", {"question_id": "q-comp-cap", "option_index": 1, "amount": "10"}),
            tx("w2", "PLACE_BET", {"question_id": "q-comp-cap", "option_index": 1, "amount": "10"}),
            tx("l1", "PLACE_BET", {"question_id": "q-comp-cap", "option_index": 0, "amount": "10"}),
            tx("asker", "VOTE_JUDGE_COMPENSATION", {"question_id": "q-comp-cap", "judge_wallet": "j1", "amount": "40"}),
            tx("co", "VOTE_JUDGE_COMPENSATION", {"question_id": "q-comp-cap", "judge_wallet": "j2", "amount": "40"}),
            tx("j1", "CAST_JUDGE_VOTE", {"question_id": "q-comp-cap", "option_index": 1}),
            tx("j2", "CAST_JUDGE_VOTE", {"question_id": "q-comp-cap", "option_index": 1}),
            tx("j3", "CAST_JUDGE_VOTE", {"question_id": "q-comp-cap", "option_index": 0}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q-comp-cap", "population_snapshot": 100}),
        ]
        for item in txs:
            chain.add_transaction(item)

        chain.produce_and_apply("val1")
        qn = chain.state.questions["q-comp-cap"]

        total_supply = chain.state.total_supply
        s_j1 = qn.judge_bonds["j1"] / total_supply
        cap_j1 = qn.total_stake() * Decimal(str(10 ** (-(float(s_j1) ** 2))))
        j1_comp_payout = chain.state.accounts["j1"].balance - Decimal("75.00000000")
        self.assertLessEqual(j1_comp_payout, cap_j1 + Decimal("0.00000001"))
        self.assertGreater(chain.state.treasury, Decimal("50"))

    def test_reputation_counter_is_non_transferable_and_capped(self) -> None:
        chain = PredicoinChain(validators=["val1"], genesis_balances={"a": Decimal("10"), "b": Decimal("1")})
        chain.state.credit("a", Decimal("100"), minted=True)

        rep_cap = chain.state.reputation_cap()
        self.assertLessEqual(chain.state.accounts["a"].minted_earned_reputation, rep_cap + Decimal("0.00000001"))
        self.assertGreater(chain.state.accounts["a"].minted_earned_reputation, Decimal("0"))

        chain.add_transaction(tx("a", "TRANSFER", {"to": "b", "amount": "5"}))
        chain.produce_and_apply("val1")

        self.assertEqual(chain.state.accounts["b"].minted_earned_reputation, Decimal("0"))

    def test_global_mint_decay_applies_to_all_mint_recipients(self) -> None:
        def run_case(params: ProtocolParams) -> tuple[Decimal, Decimal]:
            chain = PredicoinChain(
                validators=["val1"],
                params=params,
                genesis_balances={
                    "asker": Decimal("80"),
                    "coasker": Decimal("30"),
                    "w1": Decimal("30"),
                    "w2": Decimal("30"),
                    "l1": Decimal("20"),
                    "l2": Decimal("20"),
                    "l3": Decimal("20"),
                    "l4": Decimal("20"),
                    "l5": Decimal("20"),
                },
            )
            start_supply = chain.state.total_supply
            txs = [
                tx("asker", "CREATE_QUESTION", {"question_id": "q-decay", "options": ["A", "B", "C"], "stake": "40"}),
                tx("coasker", "CO_ASK", {"question_id": "q-decay", "stake": "20"}),
                tx("w1", "PLACE_BET", {"question_id": "q-decay", "option_index": 0, "amount": "10"}),
                tx("w2", "PLACE_BET", {"question_id": "q-decay", "option_index": 0, "amount": "10"}),
                tx("l1", "PLACE_BET", {"question_id": "q-decay", "option_index": 1, "amount": "10"}),
                tx("l2", "PLACE_BET", {"question_id": "q-decay", "option_index": 1, "amount": "10"}),
                tx("l3", "PLACE_BET", {"question_id": "q-decay", "option_index": 1, "amount": "10"}),
                tx("l4", "PLACE_BET", {"question_id": "q-decay", "option_index": 2, "amount": "10"}),
                tx("l5", "PLACE_BET", {"question_id": "q-decay", "option_index": 2, "amount": "10"}),
                tx("oracle", "RESOLVE_QUESTION", {"question_id": "q-decay", "winning_option": 0}),
                tx("asker", "SETTLE_QUESTION", {"question_id": "q-decay", "population_snapshot": 100}),
            ]
            for item in txs:
                chain.add_transaction(item)
            chain.produce_and_apply("val1")
            minted_delta = chain.state.total_supply - start_supply
            asker_minted = chain.state.accounts["asker"].minted_earned_total
            return minted_delta, asker_minted

        no_decay = ProtocolParams(
            mint_reward_decay_base_r=Decimal("1.00000001"),
            mint_reward_decay_exponent_k=Decimal("2"),
        )
        with_decay = ProtocolParams(
            mint_reward_decay_base_r=Decimal("10"),
            mint_reward_decay_exponent_k=Decimal("2"),
        )

        minted_no_decay, asker_no_decay = run_case(no_decay)
        minted_with_decay, asker_with_decay = run_case(with_decay)
        self.assertGreater(minted_no_decay, minted_with_decay)
        self.assertGreater(asker_no_decay, asker_with_decay)

    def test_sybil_split_wrong_side_does_not_create_false_minority_mint(self) -> None:
        chain = PredicoinChain(
            validators=["val1"],
            genesis_balances={
                "asker": Decimal("200"),
                "w1": Decimal("10"),
                "w2": Decimal("10"),
                "s1": Decimal("1"),
                "s2": Decimal("1"),
                "s3": Decimal("1"),
                "s4": Decimal("1"),
                "s5": Decimal("1"),
                "s6": Decimal("1"),
                "s7": Decimal("1"),
                "s8": Decimal("1"),
                "s9": Decimal("1"),
                "s10": Decimal("1"),
            },
        )
        start_supply = chain.state.total_supply

        txs = [
            tx("asker", "CREATE_QUESTION", {"question_id": "q-sybil", "options": ["A", "B"], "stake": "20"}),
            tx("w1", "PLACE_BET", {"question_id": "q-sybil", "option_index": 0, "amount": "1"}),
            tx("w2", "PLACE_BET", {"question_id": "q-sybil", "option_index": 0, "amount": "1"}),
            tx("s1", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s2", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s3", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s4", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s5", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s6", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s7", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s8", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s9", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("s10", "PLACE_BET", {"question_id": "q-sybil", "option_index": 1, "amount": "0.1"}),
            tx("oracle", "RESOLVE_QUESTION", {"question_id": "q-sybil", "winning_option": 0}),
            tx("asker", "SETTLE_QUESTION", {"question_id": "q-sybil", "population_snapshot": 100}),
        ]
        for item in txs:
            chain.add_transaction(item)
        chain.produce_and_apply("val1")

        self.assertEqual(chain.state.total_supply, start_supply)


if __name__ == "__main__":
    unittest.main()
