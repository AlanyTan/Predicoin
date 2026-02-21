import {
  createHash,
  createPrivateKey,
  createPublicKey,
  createSign,
  createVerify,
  generateKeyPairSync,
  hkdfSync,
  randomBytes,
  createCipheriv,
  createDecipheriv,
} from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { config } from './config.js';

const PRIVATE_KEY_PATH = join(config.certDir, 'proof-private.pem');
const PUBLIC_KEY_PATH = join(config.certDir, 'proof-public.pem');
const KEY_ID = 'proof-key-v1';

function base64UrlEncode(value) {
  return Buffer.from(value)
    .toString('base64')
    .replaceAll('+', '-')
    .replaceAll('/', '_')
    .replaceAll(/=+$/g, '');
}

function base64UrlDecode(value) {
  const normalized = value.replaceAll('-', '+').replaceAll('_', '/');
  const padding = normalized.length % 4 === 0 ? '' : '='.repeat(4 - (normalized.length % 4));
  return Buffer.from(normalized + padding, 'base64').toString('utf8');
}

function ensureKeyPair() {
  if (existsSync(PRIVATE_KEY_PATH) && existsSync(PUBLIC_KEY_PATH)) {
    return;
  }

  const { privateKey, publicKey } = generateKeyPairSync('ec', {
    namedCurve: 'prime256v1',
    privateKeyEncoding: {
      format: 'pem',
      type: 'pkcs8',
    },
    publicKeyEncoding: {
      format: 'pem',
      type: 'spki',
    },
  });

  writeFileSync(PRIVATE_KEY_PATH, privateKey, 'utf8');
  writeFileSync(PUBLIC_KEY_PATH, publicKey, 'utf8');
}

ensureKeyPair();

const privateKeyPem = readFileSync(PRIVATE_KEY_PATH, 'utf8');
const publicKeyPem = readFileSync(PUBLIC_KEY_PATH, 'utf8');
const privateKey = createPrivateKey(privateKeyPem);
const publicKey = createPublicKey(publicKeyPem);
const certificateFingerprint = createHash('sha256').update(publicKeyPem, 'utf8').digest('hex');

export function getPublicKeyPem() {
  return publicKeyPem;
}

export function getCertificateFingerprint() {
  return certificateFingerprint;
}

export function checksumFor(value) {
  return createHash('sha256').update(String(value), 'utf8').digest('hex');
}

export function canonicalJson(value) {
  if (value === null || typeof value !== 'object') {
    return JSON.stringify(value);
  }

  if (Array.isArray(value)) {
    return `[${value.map((item) => canonicalJson(item)).join(',')}]`;
  }

  const keys = Object.keys(value).sort();
  const entries = keys.map((key) => `${JSON.stringify(key)}:${canonicalJson(value[key])}`);
  return `{${entries.join(',')}}`;
}

export function signProofPayload(payload) {
  const message = canonicalJson(payload);
  const signer = createSign('sha256');
  signer.update(message);
  signer.end();
  const signature = signer.sign(privateKey, 'base64url');
  return {
    message,
    signature,
    alg: 'ES256',
    keyId: KEY_ID,
  };
}

export function createProofToken(payload) {
  const signed = signProofPayload(payload);
  const envelope = {
    payload,
    signature: signed.signature,
    alg: signed.alg,
    keyId: signed.keyId,
  };
  return base64UrlEncode(canonicalJson(envelope));
}

export function verifyProofToken(token) {
  const decoded = base64UrlDecode(token);
  const envelope = JSON.parse(decoded);

  const verifier = createVerify('sha256');
  verifier.update(canonicalJson(envelope.payload));
  verifier.end();

  const isValid = verifier.verify(publicKey, envelope.signature, 'base64url');
  return {
    isValid,
    payload: envelope.payload,
    keyId: envelope.keyId,
    alg: envelope.alg,
  };
}

function deriveKeyFromChecksum(checksum, salt) {
  return hkdfSync(
    'sha256',
    Buffer.from(checksum, 'utf8'),
    salt,
    Buffer.from(`proof-of-ai-audit:${certificateFingerprint}`, 'utf8'),
    32,
  );
}

export function encryptWithChecksum(plaintext, checksum) {
  const salt = randomBytes(16);
  const iv = randomBytes(12);
  const key = deriveKeyFromChecksum(checksum, salt);

  const cipher = createCipheriv('aes-256-gcm', key, iv);
  cipher.setAAD(Buffer.from(checksum, 'utf8'));

  const encrypted = Buffer.concat([
    cipher.update(Buffer.from(String(plaintext), 'utf8')),
    cipher.final(),
  ]);

  return {
    alg: 'AES-256-GCM',
    certFingerprint: certificateFingerprint,
    salt: salt.toString('base64url'),
    iv: iv.toString('base64url'),
    tag: cipher.getAuthTag().toString('base64url'),
    ciphertext: encrypted.toString('base64url'),
  };
}

export function decryptWithChecksum(envelope, checksum) {
  const salt = Buffer.from(envelope.salt, 'base64url');
  const iv = Buffer.from(envelope.iv, 'base64url');
  const key = deriveKeyFromChecksum(checksum, salt);

  const decipher = createDecipheriv('aes-256-gcm', key, iv);
  decipher.setAAD(Buffer.from(checksum, 'utf8'));
  decipher.setAuthTag(Buffer.from(envelope.tag, 'base64url'));

  const decrypted = Buffer.concat([
    decipher.update(Buffer.from(envelope.ciphertext, 'base64url')),
    decipher.final(),
  ]);

  return decrypted.toString('utf8');
}
