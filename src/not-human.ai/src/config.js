import { existsSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';

const DEFAULT_DATA_DIR = join(process.cwd(), 'data');

export const config = {
  port: Number.parseInt(process.env.PORT ?? '8080', 10),
  challengeTtlMs: Number.parseInt(process.env.CHALLENGE_TTL_MS ?? '60000', 10),
  maxChallengeSolveMs: Number.parseInt(process.env.AI_RESPONSE_MAX_MS ?? '8000', 10),
  challengeCompositeProbability: Number.parseFloat(process.env.CHALLENGE_COMPOSITE_PROBABILITY ?? '0.35'),
  challengeCompositeMinParts: Number.parseInt(process.env.CHALLENGE_COMPOSITE_MIN_PARTS ?? '2', 10),
  challengeCompositeMaxParts: Number.parseInt(process.env.CHALLENGE_COMPOSITE_MAX_PARTS ?? '4', 10),
  proofTtlMs: Number.parseInt(process.env.PROOF_TTL_MS ?? '30000', 10),
  proofClockSkewMs: Number.parseInt(process.env.PROOF_CLOCK_SKEW_MS ?? '3000', 10),
  maxBodyBytes: Number.parseInt(process.env.MAX_BODY_BYTES ?? '1048576', 10),
  dataDir: process.env.DATA_DIR ?? DEFAULT_DATA_DIR,
  challengeCollectionsDir: '',
  certDir: '',
  logFilePath: '',
};

config.certDir = join(config.dataDir, 'certs');
config.challengeCollectionsDir = join(config.dataDir, 'challenges', 'collections');
config.logFilePath = join(config.dataDir, 'logs', 'audit.log.ndjson');

for (const path of [
  config.dataDir,
  config.certDir,
  config.challengeCollectionsDir,
  join(config.dataDir, 'logs'),
]) {
  if (!existsSync(path)) {
    mkdirSync(path, { recursive: true });
  }
}
