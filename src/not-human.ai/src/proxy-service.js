import { randomUUID } from 'node:crypto';
import { config } from './config.js';
import {
  createChallenge,
  evaluateChallengeAnswer,
  previewRandomChallenge,
  searchChallengeCatalog,
  toPublicChallenge,
} from './challenges.js';
import {
  canonicalJson,
  checksumFor,
  createProofToken,
  verifyProofToken,
} from './crypto-utils.js';
import { writeAuditRecord } from './audit-log.js';

const sessions = new Map();
const usedProofNonces = new Map();

function nowMs() {
  return Date.now();
}

function asError(status, code, message) {
  const error = new Error(message);
  error.status = status;
  error.code = code;
  return error;
}

function parseResponseBody(text, contentType) {
  if ((contentType ?? '').toLowerCase().includes('application/json')) {
    try {
      return JSON.parse(text);
    } catch {
      return { raw: text };
    }
  }

  return { raw: text };
}

function normalizeHttpMethod(method) {
  return String(method ?? 'POST').toUpperCase();
}

function normalizeUrl(rawUrl) {
  try {
    return new URL(rawUrl).toString();
  } catch {
    throw asError(400, 'INVALID_TARGET_URL', 'target.url must be a valid absolute URL');
  }
}

function buildAudienceFromTarget(target) {
  if (target.type === 'http') {
    return `${normalizeHttpMethod(target.method)} ${normalizeUrl(target.url)}`;
  }

  if (!target.toolName) {
    throw asError(400, 'INVALID_TARGET', 'mcp target requires toolName');
  }

  return `mcp:${normalizeUrl(target.url)}#${target.toolName}`;
}

async function forwardHttp(target, proof) {
  const method = normalizeHttpMethod(target.method);
  const headers = {
    ...(target.headers ?? {}),
    'proof-of-ai-signature': proof.token,
    'proof-of-ai-checksum': proof.checksum,
    'proof-of-ai-audience': proof.audience,
  };

  let body;
  if (target.body !== undefined && method !== 'GET' && method !== 'HEAD') {
    if (typeof target.body === 'string') {
      body = target.body;
    } else {
      body = canonicalJson(target.body);
      if (!Object.keys(headers).some((name) => name.toLowerCase() === 'content-type')) {
        headers['content-type'] = 'application/json';
      }
    }
  }

  const response = await fetch(normalizeUrl(target.url), {
    method,
    headers,
    body,
  });

  const text = await response.text();
  return {
    status: response.status,
    headers: Object.fromEntries(response.headers.entries()),
    body: parseResponseBody(text, response.headers.get('content-type')),
  };
}

async function forwardMcp(target, proof) {
  const endpoint = normalizeUrl(target.url);
  if (!target.toolName) {
    throw asError(400, 'INVALID_TARGET', 'mcp target requires toolName');
  }

  const headers = {
    'content-type': 'application/json',
    'proof-of-ai-signature': proof.token,
    'proof-of-ai-checksum': proof.checksum,
    'proof-of-ai-audience': proof.audience,
    ...(target.headers ?? {}),
  };

  const initializeReq = {
    jsonrpc: '2.0',
    id: target.initializeId ?? 1,
    method: 'initialize',
    params: target.initializeParams ?? {
      protocolVersion: '2024-11-05',
      capabilities: {},
      clientInfo: {
        name: 'not-human-proxy',
        version: '0.3.0',
      },
    },
  };

  const toolCallReq = {
    jsonrpc: '2.0',
    id: target.callId ?? 2,
    method: 'tools/call',
    params: {
      name: target.toolName,
      arguments: target.arguments ?? {},
    },
  };

  const initResp = await fetch(endpoint, {
    method: 'POST',
    headers,
    body: JSON.stringify(initializeReq),
  });

  const initBodyText = await initResp.text();

  const callResp = await fetch(endpoint, {
    method: 'POST',
    headers,
    body: JSON.stringify(toolCallReq),
  });

  const callBodyText = await callResp.text();

  return {
    initialize: {
      status: initResp.status,
      body: parseResponseBody(initBodyText, initResp.headers.get('content-type')),
    },
    call: {
      status: callResp.status,
      body: parseResponseBody(callBodyText, callResp.headers.get('content-type')),
    },
  };
}

function cleanupExpiredSessions() {
  const current = nowMs();
  for (const [sessionId, session] of sessions.entries()) {
    if (session.expiresAtMs <= current) {
      sessions.delete(sessionId);
      continue;
    }

    if (session.usedAtMs && session.usedAtMs + config.challengeTtlMs <= current) {
      sessions.delete(sessionId);
    }
  }
}

function cleanupUsedProofNonces() {
  const current = nowMs();
  for (const [nonce, expiresAtMs] of usedProofNonces.entries()) {
    if (expiresAtMs <= current) {
      usedProofNonces.delete(nonce);
    }
  }
}

function consumeSessionAttempt(sessionId) {
  cleanupExpiredSessions();

  const session = sessions.get(sessionId);
  if (!session) {
    throw asError(404, 'SESSION_NOT_FOUND', 'Unknown session. Start a new challenge.');
  }

  const current = nowMs();
  if (current > session.expiresAtMs) {
    sessions.delete(sessionId);
    throw asError(401, 'SESSION_EXPIRED', 'Challenge expired. Start a new challenge.');
  }

  if (session.usedAtMs) {
    throw asError(409, 'SESSION_ALREADY_USED', 'Session already consumed. Start a new challenge.');
  }

  // Consume immediately to enforce single attempt and prevent race-based reuse.
  session.usedAtMs = current;
  return session;
}

function validateConsumedSessionAnswer(session, answer) {
  const elapsedMs = session.usedAtMs - session.createdAtMs;

  if (elapsedMs > config.maxChallengeSolveMs) {
    throw asError(401, 'TOO_SLOW_FOR_AI', 'Challenge solved too slowly for this policy.');
  }

  const evaluation = evaluateChallengeAnswer(session.challenge, answer);
  if (!evaluation.isCorrect) {
    throw asError(
      401,
      'WRONG_CHALLENGE_ANSWER',
      `Challenge answer is incorrect (${evaluation.reason}).`,
    );
  }
}

function buildProofPayload({ sessionId, checksum, targetType, audience }) {
  const issuedAtMs = nowMs();
  return {
    sessionId,
    issuedAt: new Date(issuedAtMs).toISOString(),
    expiresAt: new Date(issuedAtMs + config.proofTtlMs).toISOString(),
    checksum,
    targetType,
    audience,
    nonce: randomUUID(),
  };
}

function normalizeRequestPayload(target) {
  const targetType = target?.type;
  if (!targetType || !['http', 'mcp'].includes(targetType)) {
    throw asError(400, 'INVALID_TARGET_TYPE', 'target.type must be "http" or "mcp"');
  }

  const normalizedUrl = normalizeUrl(target.url);
  const method = targetType === 'http' ? normalizeHttpMethod(target.method) : undefined;
  const toolName = targetType === 'mcp' ? target.toolName : undefined;
  if (targetType === 'mcp' && !toolName) {
    throw asError(400, 'INVALID_TARGET', 'mcp target requires toolName');
  }

  return {
    type: targetType,
    method,
    url: normalizedUrl,
    headers: target.headers ?? {},
    body: target.body,
    toolName,
    arguments: target.arguments,
  };
}

export function startChallenge(metadata = {}) {
  cleanupExpiredSessions();

  const challenge = createChallenge({
    language: metadata.language,
    filter: metadata.challengeFilter ?? {},
    forceComposite: metadata.forceComposite === true,
    allowComposite: metadata.allowComposite !== false,
  });
  const challengePublic = toPublicChallenge(challenge);
  const sessionId = randomUUID();
  const createdAtMs = nowMs();

  sessions.set(sessionId, {
    sessionId,
    createdAtMs,
    expiresAtMs: createdAtMs + config.challengeTtlMs,
    usedAtMs: null,
    challenge,
    metadata,
  });

  return {
    sessionId,
    createdAt: new Date(createdAtMs).toISOString(),
    expiresAt: new Date(createdAtMs + config.challengeTtlMs).toISOString(),
    challenge: challengePublic,
    constraints: {
      maxSolveMs: config.maxChallengeSolveMs,
      maxAttempts: 1,
      oneTimeUse: true,
    },
  };
}

export function getSessionState(sessionId) {
  cleanupExpiredSessions();

  const session = sessions.get(sessionId);
  if (!session) {
    return null;
  }

  return {
    sessionId: session.sessionId,
    createdAt: new Date(session.createdAtMs).toISOString(),
    expiresAt: new Date(session.expiresAtMs).toISOString(),
    usedAt: session.usedAtMs ? new Date(session.usedAtMs).toISOString() : null,
  };
}

export async function proveAndForward({ sessionId, answer, target }) {
  const session = consumeSessionAttempt(sessionId);

  try {
    validateConsumedSessionAnswer(session, answer);

    const requestPayload = normalizeRequestPayload(target);
    const checksum = checksumFor(canonicalJson(requestPayload));
    const audience = buildAudienceFromTarget(requestPayload);
    const proofPayload = buildProofPayload({
      sessionId,
      checksum,
      targetType: requestPayload.type,
      audience,
    });

    const proofToken = createProofToken(proofPayload);
    const proof = {
      token: proofToken,
      checksum,
      audience,
    };

    let forwardedResponse;
    if (requestPayload.type === 'http') {
      forwardedResponse = await forwardHttp(requestPayload, proof);
    } else {
      forwardedResponse = await forwardMcp(requestPayload, proof);
    }

    // Remove expected answer immediately after attempt to limit sensitive in-memory retention.
    session.challenge.expected = undefined;
    if (Array.isArray(session.challenge.parts)) {
      for (const part of session.challenge.parts) {
        part.expected = undefined;
      }
    }

    writeAuditRecord({
      sessionId,
      action: 'forward',
      requestPayload,
      responsePayload: forwardedResponse,
      checksum,
      proofToken,
      targetType: requestPayload.type,
    });

    return {
      proof: {
        headerName: 'proof-of-ai-signature',
        checksumHeaderName: 'proof-of-ai-checksum',
        audienceHeaderName: 'proof-of-ai-audience',
        token: proofToken,
        payload: proofPayload,
      },
      forwarded: forwardedResponse,
    };
  } catch (error) {
    writeAuditRecord({
      sessionId,
      action: 'forward_failed',
      requestPayload: target ?? {},
      responsePayload: {
        error: {
          code: error.code ?? 'FORWARD_FAILED',
          message: error.message,
          status: error.status,
        },
      },
      checksum: checksumFor(canonicalJson(target ?? {})),
      proofToken: null,
      targetType: target?.type,
    });

    throw error;
  }
}

export function searchChallengeLibrary(query = {}) {
  return searchChallengeCatalog(query);
}

export function previewChallenge(query = {}) {
  return previewRandomChallenge(query);
}

export function verifyProof({ token, expectedChecksum, expectedAudience }) {
  if (!token) {
    throw asError(400, 'MISSING_TOKEN', 'token is required');
  }

  if (!expectedChecksum) {
    throw asError(400, 'MISSING_EXPECTED_CHECKSUM', 'expectedChecksum is required');
  }

  if (!expectedAudience) {
    throw asError(400, 'MISSING_EXPECTED_AUDIENCE', 'expectedAudience is required');
  }

  let verification;
  try {
    verification = verifyProofToken(token);
  } catch {
    throw asError(400, 'INVALID_TOKEN_FORMAT', 'token is malformed');
  }

  if (!verification.isValid) {
    throw asError(401, 'INVALID_SIGNATURE', 'token signature is invalid');
  }

  const payload = verification.payload ?? {};
  if (!payload.nonce || !payload.issuedAt || !payload.expiresAt) {
    throw asError(400, 'INVALID_TOKEN_PAYLOAD', 'token payload missing nonce/issuedAt/expiresAt');
  }

  if (payload.checksum !== expectedChecksum) {
    throw asError(401, 'CHECKSUM_MISMATCH', 'token checksum does not match expected checksum');
  }

  if (payload.audience !== expectedAudience) {
    throw asError(401, 'AUDIENCE_MISMATCH', 'token audience does not match expected audience');
  }

  const issuedAtMs = Date.parse(payload.issuedAt);
  const expiresAtMs = Date.parse(payload.expiresAt);
  if (!Number.isFinite(issuedAtMs) || !Number.isFinite(expiresAtMs) || issuedAtMs >= expiresAtMs) {
    throw asError(400, 'INVALID_TOKEN_TIME', 'token has invalid issuedAt/expiresAt values');
  }

  const current = nowMs();
  if (current + config.proofClockSkewMs < issuedAtMs) {
    throw asError(401, 'TOKEN_NOT_YET_VALID', 'token issuedAt is in the future');
  }

  if (current - config.proofClockSkewMs > expiresAtMs) {
    throw asError(401, 'TOKEN_EXPIRED', 'token has expired');
  }

  cleanupUsedProofNonces();
  if (usedProofNonces.has(payload.nonce)) {
    throw asError(409, 'REPLAY_DETECTED', 'token nonce was already consumed');
  }

  usedProofNonces.set(payload.nonce, expiresAtMs + config.proofClockSkewMs);

  return {
    ...verification,
    checksumMatches: true,
    audienceMatches: true,
    notExpired: true,
    replayDetected: false,
  };
}
