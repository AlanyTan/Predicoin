import { createServer } from 'node:http';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { config } from './config.js';
import { getCertificateFingerprint, getPublicKeyPem } from './crypto-utils.js';
import {
  getSessionState,
  previewChallenge,
  proveAndForward,
  searchChallengeLibrary,
  startChallenge,
  verifyProof,
} from './proxy-service.js';

const openApiPath = join(process.cwd(), 'openapi', 'openapi.json');
const openApiSpec = JSON.parse(readFileSync(openApiPath, 'utf8'));

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload);
  res.writeHead(status, {
    'content-type': 'application/json',
    'content-length': Buffer.byteLength(body, 'utf8'),
  });
  res.end(body);
}

function sendHtml(res, html) {
  res.writeHead(200, {
    'content-type': 'text/html; charset=utf-8',
    'content-length': Buffer.byteLength(html, 'utf8'),
  });
  res.end(html);
}

async function readJsonBody(req) {
  const chunks = [];
  let size = 0;

  for await (const chunk of req) {
    size += chunk.length;
    if (size > config.maxBodyBytes) {
      const error = new Error('Request body too large');
      error.status = 413;
      error.code = 'BODY_TOO_LARGE';
      throw error;
    }
    chunks.push(chunk);
  }

  if (chunks.length === 0) {
    return {};
  }

  const text = Buffer.concat(chunks).toString('utf8');
  try {
    return JSON.parse(text);
  } catch {
    const error = new Error('Body must be valid JSON');
    error.status = 400;
    error.code = 'INVALID_JSON';
    throw error;
  }
}

function swaggerHtml() {
  return `<!doctype html>
<html>
  <head>
    <meta charset="utf-8" />
    <title>Not Human Proxy API</title>
    <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
    <style>
      body { margin: 0; font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, sans-serif; }
    </style>
  </head>
  <body>
    <div id="swagger-ui"></div>
    <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
    <script>
      SwaggerUIBundle({
        url: '/openapi.json',
        dom_id: '#swagger-ui'
      });
    </script>
  </body>
</html>`;
}

const server = createServer(async (req, res) => {
  try {
    const url = new URL(req.url ?? '/', `http://${req.headers.host ?? `localhost:${config.port}`}`);

    if (req.method === 'GET' && url.pathname === '/health') {
      sendJson(res, 200, {
        status: 'ok',
        service: 'not-human-proxy',
        timestamp: new Date().toISOString(),
      });
      return;
    }

    if (req.method === 'GET' && url.pathname === '/openapi.json') {
      sendJson(res, 200, openApiSpec);
      return;
    }

    if (req.method === 'GET' && url.pathname === '/docs') {
      sendHtml(res, swaggerHtml());
      return;
    }

    if (req.method === 'GET' && url.pathname === '/v1/public-key') {
      sendJson(res, 200, {
        keyId: 'proof-key-v1',
        algorithm: 'ES256',
        certFingerprint: getCertificateFingerprint(),
        publicKeyPem: getPublicKeyPem(),
      });
      return;
    }

    if (req.method === 'POST' && url.pathname === '/v1/challenge/start') {
      const body = await readJsonBody(req);
      const challenge = startChallenge(body.metadata ?? {});
      sendJson(res, 201, challenge);
      return;
    }

    if (req.method === 'POST' && url.pathname === '/v1/challenges/search') {
      const body = await readJsonBody(req);
      const result = searchChallengeLibrary(body ?? {});
      sendJson(res, 200, result);
      return;
    }

    if (req.method === 'POST' && url.pathname === '/v1/challenges/random') {
      const body = await readJsonBody(req);
      const result = previewChallenge(body ?? {});
      sendJson(res, 200, result);
      return;
    }

    if (req.method === 'GET' && url.pathname.startsWith('/v1/sessions/')) {
      const sessionId = url.pathname.replace('/v1/sessions/', '');
      const state = getSessionState(sessionId);
      if (!state) {
        sendJson(res, 404, {
          error: {
            code: 'SESSION_NOT_FOUND',
            message: 'Unknown session',
          },
        });
        return;
      }

      sendJson(res, 200, state);
      return;
    }

    if (req.method === 'POST' && url.pathname === '/v1/proxy/forward') {
      const body = await readJsonBody(req);
      const result = await proveAndForward({
        sessionId: body.sessionId,
        answer: body.answer,
        target: body.target,
      });
      sendJson(res, 200, result);
      return;
    }

    if (req.method === 'POST' && url.pathname === '/v1/proof/verify') {
      const body = await readJsonBody(req);
      const result = verifyProof({
        token: body.token,
        expectedChecksum: body.expectedChecksum,
        expectedAudience: body.expectedAudience,
      });
      sendJson(res, 200, result);
      return;
    }

    sendJson(res, 404, {
      error: {
        code: 'NOT_FOUND',
        message: 'Route not found',
      },
    });
  } catch (error) {
    sendJson(res, error.status ?? 500, {
      error: {
        code: error.code ?? 'INTERNAL_ERROR',
        message: error.message ?? 'Unexpected error',
      },
    });
  }
});

server.listen(config.port, () => {
  // eslint-disable-next-line no-console
  console.log(`not-human-proxy listening on http://localhost:${config.port}`);
});
