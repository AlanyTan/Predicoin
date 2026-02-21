import test from 'node:test';
import assert from 'node:assert/strict';
import { createProofToken } from '../src/crypto-utils.js';
import { proveAndForward, startChallenge, verifyProof } from '../src/proxy-service.js';

function buildTokenPayload(overrides = {}) {
  const now = Date.now();
  return {
    sessionId: 'session-1',
    issuedAt: new Date(now - 1_000).toISOString(),
    expiresAt: new Date(now + 10_000).toISOString(),
    checksum: 'abc123',
    targetType: 'http',
    audience: 'POST https://example.com/api',
    nonce: 'nonce-1',
    ...overrides,
  };
}

test('verifyProof requires checksum and audience and blocks replay', () => {
  const payload = buildTokenPayload();
  const token = createProofToken(payload);

  assert.throws(() => verifyProof({ token }), /expectedChecksum is required/);
  assert.throws(
    () => verifyProof({ token, expectedChecksum: payload.checksum }),
    /expectedAudience is required/,
  );

  const first = verifyProof({
    token,
    expectedChecksum: payload.checksum,
    expectedAudience: payload.audience,
  });

  assert.equal(first.isValid, true);
  assert.equal(first.checksumMatches, true);
  assert.equal(first.audienceMatches, true);

  assert.throws(
    () => verifyProof({
      token,
      expectedChecksum: payload.checksum,
      expectedAudience: payload.audience,
    }),
    /nonce was already consumed/,
  );
});

test('verifyProof rejects expired token', () => {
  const payload = buildTokenPayload({
    nonce: 'nonce-expired',
    issuedAt: new Date(Date.now() - 30_000).toISOString(),
    expiresAt: new Date(Date.now() - 10_000).toISOString(),
  });

  const token = createProofToken(payload);

  assert.throws(
    () =>
      verifyProof({
        token,
        expectedChecksum: payload.checksum,
        expectedAudience: payload.audience,
      }),
    /token has expired/,
  );
});

test('challenge session is consumed on first forward attempt', async () => {
  const challenge = startChallenge();

  await assert.rejects(
    () =>
      proveAndForward({
        sessionId: challenge.sessionId,
        answer: 'definitely-wrong',
        target: {
          type: 'http',
          url: 'https://example.com/anything',
          method: 'POST',
          body: { hello: 'world' },
        },
      }),
    /Challenge answer is incorrect/,
  );

  await assert.rejects(
    () =>
      proveAndForward({
        sessionId: challenge.sessionId,
        answer: 'definitely-wrong',
        target: {
          type: 'http',
          url: 'https://example.com/anything',
          method: 'POST',
          body: { hello: 'world' },
        },
      }),
    /Session already consumed/,
  );
});
