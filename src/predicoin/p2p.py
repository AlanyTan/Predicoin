"""Minimal JSON-over-TCP gossip layer for Predicoin PoC."""

from __future__ import annotations

import contextlib
import asyncio
import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from .blockchain import (
    ChainError,
    PredicoinChain,
    block_from_dict,
    block_to_dict,
    tx_from_dict,
    tx_to_dict,
)
from .models import Transaction


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Peer:
    host: str
    port: int


@dataclass
class NodeConfig:
    node_id: str
    host: str
    port: int
    validators: list[str]
    peers: list[Peer] = field(default_factory=list)
    proposer_interval_sec: int = 5


class P2PNode:
    def __init__(self, config: NodeConfig, genesis_balances: dict[str, Decimal] | None = None) -> None:
        self.config = config
        self.chain = PredicoinChain(validators=config.validators, genesis_balances=genesis_balances)
        self._peer_set: set[Peer] = set(config.peers)
        self._seen_blocks: set[str] = {self.chain.tip_hash}

    def make_tx(self, tx_type: str, sender: str, payload: dict[str, Any]) -> Transaction:
        return Transaction(
            tx_id=f"{sender}-{int(time.time() * 1000)}-{uuid.uuid4().hex[:8]}",
            tx_type=tx_type,
            sender=sender,
            payload=payload,
            timestamp=int(time.time()),
        )

    async def run(self) -> None:
        server = await asyncio.start_server(self._handle_conn, self.config.host, self.config.port)
        logger.info("node %s listening on %s:%d", self.config.node_id, self.config.host, self.config.port)

        async with server:
            proposer_task = asyncio.create_task(self._proposer_loop())
            try:
                await server.serve_forever()
            finally:
                proposer_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await proposer_task

    async def submit_transaction(self, tx: Transaction, broadcast: bool = True) -> None:
        try:
            self.chain.add_transaction(tx)
        except ChainError as err:
            logger.warning("rejected tx %s: %s", tx.tx_id, err)
            return

        if broadcast:
            await self._broadcast({"type": "tx", "tx": tx_to_dict(tx)})

    async def _proposer_loop(self) -> None:
        while True:
            await asyncio.sleep(self.config.proposer_interval_sec)
            if not self.chain.mempool:
                continue

            next_height = self.chain.tip.height + 1
            expected = self.chain.expected_proposer(next_height)
            if expected != self.config.node_id:
                continue

            try:
                block = self.chain.produce_and_apply(self.config.node_id)
            except ChainError as err:
                logger.warning("block proposal failed: %s", err)
                continue

            block_hash = self.chain.block_hash(block)
            self._seen_blocks.add(block_hash)
            logger.info("proposed block %d (%d tx)", block.height, len(block.txs))
            await self._broadcast({"type": "block", "block": block_to_dict(block)})

    async def _handle_conn(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        addr = writer.get_extra_info("peername")
        logger.debug("incoming connection from %s", addr)

        try:
            while True:
                line = await reader.readline()
                if not line:
                    break
                message = json.loads(line.decode("utf-8"))
                await self._handle_message(message)
        except Exception as err:
            logger.warning("connection error from %s: %s", addr, err)
        finally:
            writer.close()
            await writer.wait_closed()

    async def _handle_message(self, message: dict[str, Any]) -> None:
        mtype = message.get("type")

        if mtype == "hello":
            peer_host = str(message.get("host", ""))
            peer_port = int(message.get("port", 0))
            if peer_host and peer_port:
                self._peer_set.add(Peer(host=peer_host, port=peer_port))
            return

        if mtype == "tx":
            tx = tx_from_dict(message["tx"])
            await self.submit_transaction(tx, broadcast=False)
            return

        if mtype == "block":
            block = block_from_dict(message["block"])
            block_hash = self.chain.block_hash(block)
            if block_hash in self._seen_blocks:
                return

            try:
                self.chain.apply_block(block)
                self._seen_blocks.add(block_hash)
                logger.info("accepted block %d (%d tx)", block.height, len(block.txs))
            except ChainError as err:
                logger.warning("rejected block %d: %s", block.height, err)
            return

        logger.debug("unknown message type: %s", mtype)

    async def _broadcast(self, message: dict[str, Any]) -> None:
        if not self._peer_set:
            return

        payload = (json.dumps(message, separators=(",", ":")) + "\n").encode("utf-8")
        coros = [self._send_to_peer(peer, payload) for peer in self._peer_set]
        await asyncio.gather(*coros, return_exceptions=True)

    async def _send_to_peer(self, peer: Peer, payload: bytes) -> None:
        try:
            reader, writer = await asyncio.open_connection(peer.host, peer.port)
            writer.write(payload)
            await writer.drain()
            writer.close()
            await writer.wait_closed()
        except Exception as err:
            logger.debug("failed sending to %s:%d (%s)", peer.host, peer.port, err)
