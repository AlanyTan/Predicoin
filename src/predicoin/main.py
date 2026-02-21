"""Bootstrap CLI for Predicoin PoC."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import time
import uuid
from decimal import Decimal

from .blockchain import PredicoinChain
from .models import Transaction
from .p2p import NodeConfig, P2PNode, Peer


def _parse_decimal_map(raw: str) -> dict[str, Decimal]:
    if not raw:
        return {}
    result: dict[str, Decimal] = {}
    for item in raw.split(","):
        name, amount = item.split(":", 1)
        result[name.strip()] = Decimal(amount.strip())
    return result


def _parse_peers(raw: str) -> list[Peer]:
    if not raw:
        return []
    peers: list[Peer] = []
    for item in raw.split(","):
        host, port = item.split(":", 1)
        peers.append(Peer(host=host.strip(), port=int(port.strip())))
    return peers


def _tx(sender: str, tx_type: str, payload: dict) -> Transaction:
    return Transaction(
        tx_id=f"{sender}-{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}",
        tx_type=tx_type,
        sender=sender,
        payload=payload,
        timestamp=int(time.time()),
    )


def run_demo() -> None:
    validators = ["val1"]
    balances = {
        "alice": Decimal("500"),
        "bob": Decimal("300"),
        "carol": Decimal("300"),
        "dave": Decimal("300"),
        "erin": Decimal("300"),
        "frank": Decimal("300"),
        "gina": Decimal("300"),
        "hank": Decimal("300"),
        "ivy": Decimal("300"),
    }
    chain = PredicoinChain(validators=validators, genesis_balances=balances)
    start_supply = chain.state.total_supply

    txs = [
        _tx(
            "alice",
            "CREATE_QUESTION",
            {
                "question_id": "q-weather-2030",
                "options": ["YES", "NO", "UNKNOWN"],
                "stake": "100",
                "metadata": "Will location X exceed threshold Y in 2030?",
            },
        ),
        _tx("bob", "CO_ASK", {"question_id": "q-weather-2030", "stake": "20"}),
        _tx("carol", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 0, "amount": "40"}),
        _tx("dave", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 0, "amount": "30"}),
        _tx("erin", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 1, "amount": "20"}),
        _tx("frank", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 1, "amount": "20"}),
        _tx("gina", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 1, "amount": "20"}),
        _tx("hank", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 2, "amount": "15"}),
        _tx("ivy", "PLACE_BET", {"question_id": "q-weather-2030", "option_index": 2, "amount": "15"}),
        _tx(
            "oracle1",
            "RESOLVE_QUESTION",
            {"question_id": "q-weather-2030", "winning_option": 0, "proof": "demo-proof"},
        ),
        _tx("alice", "SETTLE_QUESTION", {"question_id": "q-weather-2030", "population_snapshot": 100}),
    ]

    for tx in txs:
        chain.add_transaction(tx)

    block = chain.produce_and_apply("val1")

    qn = chain.state.questions["q-weather-2030"]
    output = {
        "block_height": block.height,
        "question_state": qn.state.value,
        "treasury": str(chain.state.treasury),
        "total_supply": str(chain.state.total_supply),
        "minted_in_demo": str(chain.state.total_supply - start_supply),
        "accounts": {
            user: {"balance": str(acct.balance), "locked": str(acct.locked)}
            for user, acct in sorted(chain.state.accounts.items())
        },
    }
    print(json.dumps(output, indent=2, sort_keys=True))


async def run_node(args: argparse.Namespace) -> None:
    validators = [v.strip() for v in args.validators.split(",") if v.strip()]
    node = P2PNode(
        config=NodeConfig(
            node_id=args.node_id,
            host=args.host,
            port=args.port,
            validators=validators,
            peers=_parse_peers(args.peers),
            proposer_interval_sec=args.interval,
        ),
        genesis_balances=_parse_decimal_map(args.genesis),
    )
    await node.run()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Predicoin PoC")
    parser.add_argument("--log-level", default="INFO", help="DEBUG, INFO, WARNING")

    sub = parser.add_subparsers(dest="cmd", required=True)

    demo = sub.add_parser("demo", help="Run local deterministic demo")
    demo.set_defaults(func=lambda _: run_demo())

    node = sub.add_parser("node", help="Run P2P node")
    node.add_argument("--node-id", required=True)
    node.add_argument("--host", default="127.0.0.1")
    node.add_argument("--port", type=int, required=True)
    node.add_argument("--validators", required=True, help="Comma-separated validator IDs")
    node.add_argument("--peers", default="", help="Comma-separated host:port list")
    node.add_argument("--genesis", default="", help="Comma-separated user:amount list")
    node.add_argument("--interval", type=int, default=5, help="Proposer tick interval in seconds")
    node.set_defaults(func=lambda a: asyncio.run(run_node(a)))

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO))
    args.func(args)


if __name__ == "__main__":
    main()
