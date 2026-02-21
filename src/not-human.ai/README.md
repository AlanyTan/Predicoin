# Not Human Proxy

`not-human-proxy` verifies that a caller can solve a fast challenge, then forwards one target call with signed proof headers.

It exposes:
- HTTP API with OpenAPI/Swagger docs
- MCP server over stdio for challenge flow, catalog search, and judge helper tools

## Current capabilities

- One-attempt challenge sessions (the first `/v1/proxy/forward` attempt consumes the session, pass or fail)
- Dynamic data-driven challenges from JSON collections (NoSQL-style documents)
- Diverse challenge generators:
  - Math (`square_factorial`, modular arithmetic)
  - Logic (`sequence_next`)
  - Text reasoning (`reverse`, `caesar_decode`, token sorting)
  - Structured JSON (`path extraction`, aggregate sum)
  - Composite bundles (multiple sub-challenges returned as one JSON-answer challenge)
- Signed forwarding proof headers:
  - `proof-of-ai-signature`
  - `proof-of-ai-checksum`
  - `proof-of-ai-audience`
- Proof verification with required checksum + audience binding, nonce replay defense, and expiration checks
- Encrypted audit logging bound to request checksum and certificate fingerprint

## Challenge data model

Challenge documents are stored under:
- `data/challenges/collections/math_logic.json`
- `data/challenges/collections/text_reasoning.json`
- `data/challenges/collections/structured_json.json`
- `data/challenges/collections/composite_recipes.json`

These files are loaded like NoSQL collections and support:
- Basic search by `type`, `generator`, `difficulty`, `language`, `tags`, `collectionId`
- Weighted random selection
- Randomized ordering for query results

## Run

```bash
npm start
```

Server defaults to `http://localhost:8080`.

Swagger UI: `http://localhost:8080/docs`
OpenAPI JSON: `http://localhost:8080/openapi.json`

MCP server (stdio):

```bash
npm run start:mcp
```

## HTTP endpoints

- `POST /v1/challenge/start` start one challenge session
- `POST /v1/challenges/search` search challenge catalog documents
- `POST /v1/challenges/random` preview a random generated challenge
- `POST /v1/proxy/forward` answer challenge and forward one request
- `POST /v1/proof/verify` verify proof token

## HTTP flow example

1. Start challenge:

```bash
curl -s -X POST http://localhost:8080/v1/challenge/start \
  -H 'content-type: application/json' \
  -d '{"metadata":{"forceComposite":true}}'
```

2. Solve challenge and forward one HTTP request:

```bash
curl -s -X POST http://localhost:8080/v1/proxy/forward \
  -H 'content-type: application/json' \
  -d '{
    "sessionId":"<session-id>",
    "answer": {"part_1":"...","part_2":"..."},
    "target":{
      "type":"http",
      "url":"https://httpbin.org/anything",
      "method":"POST",
      "body":{"hello":"world"}
    }
  }'
```

3. Verify token:

```bash
curl -s -X POST http://localhost:8080/v1/proof/verify \
  -H 'content-type: application/json' \
  -d '{
    "token":"<token>",
    "expectedChecksum":"<checksum-from-header>",
    "expectedAudience":"<audience-from-header>"
  }'
```

## MCP tools

Challenge/proxy tools:
- `start_ai_challenge`
- `prove_and_forward`
- `verify_proof_token`
- `search_challenge_catalog`
- `preview_random_challenge`

Judge helper tools:
- `judge_eval_expression`
- `judge_extract_json_path`
- `judge_transform_text`

## Configuration

- `PORT` (default `8080`)
- `CHALLENGE_TTL_MS` (default `60000`)
- `AI_RESPONSE_MAX_MS` (default `8000`)
- `CHALLENGE_COMPOSITE_PROBABILITY` (default `0.35`)
- `CHALLENGE_COMPOSITE_MIN_PARTS` (default `2`)
- `CHALLENGE_COMPOSITE_MAX_PARTS` (default `4`)
- `PROOF_TTL_MS` (default `30000`)
- `PROOF_CLOCK_SKEW_MS` (default `3000`)
- `MAX_BODY_BYTES` (default `1048576`)
- `DATA_DIR` (default `./data`)

## Security note on audit encryption

Audit request/response blobs are encrypted with a key derived from request checksum + random salt + certificate fingerprint. Decryption requires the exact request body checksum.
