import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createProofToken,
  decryptWithChecksum,
  encryptWithChecksum,
  verifyProofToken,
} from '../src/crypto-utils.js';

test('proof token signs and verifies', () => {
  const token = createProofToken({
    sessionId: 'abc',
    timestamp: '2026-02-15T00:00:00.000Z',
    checksum: '1234',
    targetType: 'http',
    nonce: 'n1',
  });

  const verification = verifyProofToken(token);
  assert.equal(verification.isValid, true);
  assert.equal(verification.payload.sessionId, 'abc');
});

test('checksum-bound encryption roundtrip', () => {
  const checksum = 'checksum-123';
  const encrypted = encryptWithChecksum('secret payload', checksum);
  const decrypted = decryptWithChecksum(encrypted, checksum);
  assert.equal(decrypted, 'secret payload');

  assert.throws(() => decryptWithChecksum(encrypted, 'different-checksum'));
});
