import { appendFileSync } from 'node:fs';
import { config } from './config.js';
import { canonicalJson, encryptWithChecksum } from './crypto-utils.js';

export function writeAuditRecord({
  sessionId,
  action,
  requestPayload,
  responsePayload,
  checksum,
  proofToken,
  targetType,
}) {
  const requestText = typeof requestPayload === 'string' ? requestPayload : canonicalJson(requestPayload);
  const responseText = typeof responsePayload === 'string' ? responsePayload : canonicalJson(responsePayload);

  const record = {
    timestamp: new Date().toISOString(),
    sessionId,
    action,
    targetType,
    checksum,
    proofToken,
    encryptedRequest: encryptWithChecksum(requestText, checksum),
    encryptedResponse: encryptWithChecksum(responseText, checksum),
  };

  appendFileSync(config.logFilePath, `${JSON.stringify(record)}\n`, 'utf8');
}
