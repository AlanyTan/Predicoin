import {
  previewChallenge,
  proveAndForward,
  searchChallengeLibrary,
  startChallenge,
  verifyProof,
} from './proxy-service.js';
import {
  judgeEvalExpression,
  judgeExtractJsonPath,
  judgeTransformText,
} from './judge-tools.js';

function sendMessage(message) {
  const json = JSON.stringify(message);
  const output = `Content-Length: ${Buffer.byteLength(json, 'utf8')}\r\n\r\n${json}`;
  process.stdout.write(output);
}

function ok(id, result) {
  sendMessage({ jsonrpc: '2.0', id, result });
}

function fail(id, code, message, data) {
  sendMessage({
    jsonrpc: '2.0',
    id,
    error: {
      code,
      message,
      data,
    },
  });
}

const tools = [
  {
    name: 'start_ai_challenge',
    description: 'Create a one-time challenge to prove the caller behaves as AI.',
    inputSchema: {
      type: 'object',
      properties: {
        metadata: {
          type: 'object',
          additionalProperties: true,
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'prove_and_forward',
    description: 'Solve challenge and forward exactly one call (HTTP or MCP-over-HTTP).',
    inputSchema: {
      type: 'object',
      required: ['sessionId', 'answer', 'target'],
      properties: {
        sessionId: { type: 'string' },
        answer: {},
        target: {
          type: 'object',
          required: ['type', 'url'],
          properties: {
            type: { type: 'string', enum: ['http', 'mcp'] },
            url: { type: 'string' },
            method: { type: 'string' },
            headers: { type: 'object', additionalProperties: { type: 'string' } },
            body: {},
            toolName: { type: 'string' },
            arguments: { type: 'object', additionalProperties: true },
          },
          additionalProperties: true,
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'verify_proof_token',
    description: 'Verify a proof-of-ai-signature token using proxy public key.',
    inputSchema: {
      type: 'object',
      required: ['token', 'expectedChecksum', 'expectedAudience'],
      properties: {
        token: { type: 'string' },
        expectedChecksum: { type: 'string' },
        expectedAudience: { type: 'string' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'search_challenge_catalog',
    description: 'Search challenge data points from JSON collections (NoSQL-style).',
    inputSchema: {
      type: 'object',
      properties: {
        type: { type: 'string' },
        generator: { type: 'string' },
        difficulty: { type: 'string' },
        language: { type: 'string' },
        collectionId: { type: 'string' },
        tags: {
          oneOf: [
            { type: 'string' },
            { type: 'array', items: { type: 'string' } },
          ],
        },
        limit: { type: 'integer' },
        recipeLimit: { type: 'integer' },
        randomize: { type: 'boolean' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'preview_random_challenge',
    description: 'Generate a random challenge preview (without session/proxy forwarding).',
    inputSchema: {
      type: 'object',
      properties: {
        language: { type: 'string' },
        forceComposite: { type: 'boolean' },
        allowComposite: { type: 'boolean' },
        filter: {
          type: 'object',
          additionalProperties: true,
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'judge_eval_expression',
    description: 'Judge helper: evaluate a constrained arithmetic expression.',
    inputSchema: {
      type: 'object',
      required: ['expression'],
      properties: {
        expression: { type: 'string' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'judge_extract_json_path',
    description: 'Judge helper: extract a value from JSON payload using dot/bracket path.',
    inputSchema: {
      type: 'object',
      required: ['payload', 'path'],
      properties: {
        payload: {},
        path: { type: 'string' },
      },
      additionalProperties: false,
    },
  },
  {
    name: 'judge_transform_text',
    description: 'Judge helper: transform text (reverse/lowercase/uppercase/caesar_decode).',
    inputSchema: {
      type: 'object',
      required: ['operation', 'text'],
      properties: {
        operation: {
          type: 'string',
          enum: ['reverse', 'lowercase', 'uppercase', 'caesar_decode'],
        },
        text: { type: 'string' },
        shift: { type: 'integer' },
      },
      additionalProperties: false,
    },
  },
];

function toolResult(value) {
  return {
    content: [
      {
        type: 'text',
        text: JSON.stringify(value),
      },
    ],
  };
}

async function handleRequest(message) {
  const { id, method, params } = message;

  if (method === 'initialize') {
    ok(id, {
      protocolVersion: '2024-11-05',
      capabilities: {
        tools: {},
      },
      serverInfo: {
        name: 'not-human-proxy-mcp',
        version: '0.3.0',
      },
    });
    return;
  }

  if (method === 'tools/list') {
    ok(id, { tools });
    return;
  }

  if (method === 'tools/call') {
    const name = params?.name;
    const args = params?.arguments ?? {};

    try {
      if (name === 'start_ai_challenge') {
        const challenge = startChallenge(args.metadata ?? {});
        ok(id, toolResult(challenge));
        return;
      }

      if (name === 'prove_and_forward') {
        const result = await proveAndForward({
          sessionId: args.sessionId,
          answer: args.answer,
          target: args.target,
        });

        ok(id, toolResult(result));
        return;
      }

      if (name === 'verify_proof_token') {
        const verification = verifyProof({
          token: args.token,
          expectedChecksum: args.expectedChecksum,
          expectedAudience: args.expectedAudience,
        });

        ok(id, toolResult(verification));
        return;
      }

      if (name === 'search_challenge_catalog') {
        const catalog = searchChallengeLibrary(args);
        ok(id, toolResult(catalog));
        return;
      }

      if (name === 'preview_random_challenge') {
        const challenge = previewChallenge(args);
        ok(id, toolResult(challenge));
        return;
      }

      if (name === 'judge_eval_expression') {
        const result = judgeEvalExpression(args.expression);
        ok(id, toolResult(result));
        return;
      }

      if (name === 'judge_extract_json_path') {
        const result = judgeExtractJsonPath(args.payload, args.path);
        ok(id, toolResult(result));
        return;
      }

      if (name === 'judge_transform_text') {
        const result = judgeTransformText({
          operation: args.operation,
          text: args.text,
          shift: args.shift,
        });
        ok(id, toolResult(result));
        return;
      }

      fail(id, -32602, `Unknown tool: ${name}`);
    } catch (error) {
      fail(id, -32000, error.message ?? 'Tool call failed', {
        code: error.code,
        status: error.status,
      });
    }
    return;
  }

  fail(id, -32601, `Unknown method: ${method}`);
}

let buffer = '';

function tryReadMessage() {
  const separator = '\r\n\r\n';
  const headerEnd = buffer.indexOf(separator);
  if (headerEnd === -1) {
    return null;
  }

  const header = buffer.slice(0, headerEnd);
  const match = header.match(/Content-Length:\s*(\d+)/i);
  if (!match) {
    throw new Error('Missing Content-Length header');
  }

  const contentLength = Number.parseInt(match[1], 10);
  const start = headerEnd + separator.length;
  const end = start + contentLength;
  if (buffer.length < end) {
    return null;
  }

  const payload = buffer.slice(start, end);
  buffer = buffer.slice(end);
  return JSON.parse(payload);
}

process.stdin.setEncoding('utf8');
process.stdin.on('data', async (chunk) => {
  buffer += chunk;

  while (true) {
    let message;
    try {
      message = tryReadMessage();
    } catch (error) {
      fail(null, -32700, 'Parse error', { detail: error.message });
      buffer = '';
      return;
    }

    if (!message) {
      return;
    }

    await handleRequest(message);
  }
});
