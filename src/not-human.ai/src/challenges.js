import { randomInt, randomUUID } from 'node:crypto';
import { config } from './config.js';
import {
  pickRandomChallengeTemplate,
  pickRandomChallengeTemplates,
  pickRandomCompositeRecipe,
  searchChallengeTemplates,
  searchCompositeRecipes,
} from './challenge-store.js';

const FALLBACK_LANGUAGE = 'en';

function normalizeText(value) {
  return String(value ?? '')
    .trim()
    .replaceAll(/\s+/g, ' ')
    .toLowerCase();
}

function asInt(value, fallback) {
  const parsed = Number.parseInt(String(value ?? ''), 10);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function randomRange(min, max) {
  const safeMin = Math.min(min, max);
  const safeMax = Math.max(min, max);
  return randomInt(safeMin, safeMax + 1);
}

function chance(probability) {
  const clamped = Math.max(0, Math.min(1, Number(probability) || 0));
  if (clamped <= 0) {
    return false;
  }

  if (clamped >= 1) {
    return true;
  }

  const threshold = Math.floor(clamped * 1_000_000);
  return randomInt(0, 1_000_000) < threshold;
}

function pickOne(values) {
  if (!Array.isArray(values) || values.length === 0) {
    return null;
  }

  return values[randomInt(0, values.length)];
}

function interpolate(value, variables) {
  if (typeof value === 'string') {
    return value.replaceAll(/\{\{\s*([a-zA-Z0-9_]+)\s*\}\}/g, (_, key) => {
      if (Object.hasOwn(variables, key)) {
        return String(variables[key]);
      }
      return '';
    });
  }

  if (Array.isArray(value)) {
    return value.map((item) => interpolate(item, variables));
  }

  if (value && typeof value === 'object') {
    const entries = Object.entries(value).map(([key, item]) => [key, interpolate(item, variables)]);
    return Object.fromEntries(entries);
  }

  return value;
}

function localizedTemplate(templateMap, language) {
  if (!templateMap || typeof templateMap !== 'object') {
    return '';
  }

  return templateMap[language] ?? templateMap[FALLBACK_LANGUAGE] ?? Object.values(templateMap)[0] ?? '';
}

function chooseLanguage(template, preferredLanguage) {
  if (preferredLanguage && template.languages.includes(preferredLanguage)) {
    return preferredLanguage;
  }

  return pickOne(template.languages) ?? FALLBACK_LANGUAGE;
}

function factorial(value) {
  let result = 1n;
  for (let current = 2n; current <= BigInt(value); current += 1n) {
    result *= current;
  }
  return result.toString();
}

function caesarShift(text, shift) {
  const a = 'A'.charCodeAt(0);
  const z = 'Z'.charCodeAt(0);

  return text
    .split('')
    .map((char) => {
      const code = char.charCodeAt(0);
      if (code < a || code > z) {
        return char;
      }

      const offset = ((code - a + shift) % 26 + 26) % 26;
      return String.fromCharCode(a + offset);
    })
    .join('');
}

function randomWord() {
  const syllables = [
    'al', 'pha', 'be', 'ta', 'chi', 'delta', 'echo', 'flux', 'gamma', 'helix', 'ion',
    'juno', 'kilo', 'luma', 'meta', 'nova', 'orion', 'pico', 'quark', 'rune', 'sigma',
    'terra', 'ultra', 'vector', 'warp', 'xeno', 'yotta', 'zen',
  ];

  const size = randomRange(2, 4);
  let output = '';
  for (let i = 0; i < size; i += 1) {
    output += pickOne(syllables);
  }
  return output;
}

function jsonPathGet(payload, path) {
  const tokens = path
    .replaceAll(/\[(\d+)\]/g, '.$1')
    .split('.')
    .filter(Boolean);

  let current = payload;
  for (const token of tokens) {
    if (current === null || current === undefined || !Object.hasOwn(current, token)) {
      return undefined;
    }
    current = current[token];
  }

  return current;
}

function generatorSquareFactorial(template) {
  const spec = template.variableSpec?.n ?? { min: 2, max: 8 };
  const n = randomRange(asInt(spec.min, 2), asInt(spec.max, 8));
  const square = n * n;

  return {
    variables: {
      n,
      square,
    },
    payload: {
      operation: 'factorial(square(n))',
      n,
      square,
    },
    expected: {
      format: 'number',
      value: factorial(square),
    },
  };
}

function generatorModExpression(template) {
  const spec = template.variableSpec ?? {};
  const a = randomRange(asInt(spec.a?.min, 11), asInt(spec.a?.max, 97));
  const b = randomRange(asInt(spec.b?.min, 7), asInt(spec.b?.max, 89));
  const c = randomRange(asInt(spec.c?.min, 3), asInt(spec.c?.max, 211));
  const m = randomRange(asInt(spec.m?.min, 11), asInt(spec.m?.max, 101));

  return {
    variables: {
      a,
      b,
      c,
      m,
    },
    payload: {
      expression: `(${a} * ${b} + ${c}) mod ${m}`,
      a,
      b,
      c,
      m,
    },
    expected: {
      format: 'number',
      value: String((a * b + c) % m),
    },
  };
}

function generatorSequenceNext(template) {
  const length = randomRange(
    asInt(template.variableSpec?.length?.min, 5),
    asInt(template.variableSpec?.length?.max, 7),
  );

  const mode = pickOne(['arithmetic', 'geometric', 'fibonacci']);
  let sequence = [];
  let expected;

  if (mode === 'arithmetic') {
    const start = randomRange(3, 40);
    const step = randomRange(2, 11);
    sequence = Array.from({ length }, (_, index) => start + (step * index));
    expected = start + (step * length);
  } else if (mode === 'geometric') {
    const start = randomRange(2, 6);
    const ratio = randomRange(2, 4);
    sequence = Array.from({ length }, (_, index) => start * (ratio ** index));
    expected = start * (ratio ** length);
  } else {
    const first = randomRange(1, 9);
    const second = randomRange(2, 12);
    sequence = [first, second];
    while (sequence.length < length) {
      const last = sequence[sequence.length - 1];
      const prev = sequence[sequence.length - 2];
      sequence.push(last + prev);
    }
    expected = sequence[sequence.length - 1] + sequence[sequence.length - 2];
  }

  return {
    variables: {
      sequence: sequence.join(', '),
      mode,
    },
    payload: {
      sequence,
      note: 'Find the next integer in the pattern.',
    },
    expected: {
      format: 'number',
      value: String(expected),
    },
  };
}

function generatorReversePhrase(template) {
  const phrases = template.variableSpec?.phrasePool ?? [];
  const phrase = pickOne(phrases) ?? 'The quick brown fox jumps over the lazy dog';

  return {
    variables: {
      phrase,
    },
    payload: {
      phrase,
      transformation: 'reverse_characters',
    },
    expected: {
      format: 'text',
      value: phrase.split('').reverse().join(''),
    },
  };
}

function generatorCaesarDecode(template) {
  const spec = template.variableSpec ?? {};
  const shift = randomRange(asInt(spec.shift?.min, 1), asInt(spec.shift?.max, 7));
  const plain = pickOne(spec.plainPool) ?? 'VERIFY PROOF HEADER';
  const cipherText = caesarShift(plain, shift);

  return {
    variables: {
      shift,
      cipherText,
    },
    payload: {
      cipherText,
      shift,
      transform: 'caesar_decode',
    },
    expected: {
      format: 'text',
      value: plain,
    },
  };
}

function generatorSortTokens(template) {
  const pool = template.variableSpec?.tokenPool ?? [];
  const pickCount = randomRange(
    asInt(template.variableSpec?.pickCount?.min, 5),
    asInt(template.variableSpec?.pickCount?.max, 8),
  );

  const mutablePool = pool.length > 0 ? pool.slice() : ['orion', 'delta', 'quartz', 'zen', 'nebula'];
  const tokens = [];
  while (tokens.length < Math.min(pickCount, mutablePool.length)) {
    const index = randomInt(0, mutablePool.length);
    tokens.push(mutablePool[index]);
    mutablePool.splice(index, 1);
  }

  const expectedArray = tokens
    .slice()
    .sort((left, right) => right.length - left.length || left.localeCompare(right));

  return {
    variables: {
      tokens: JSON.stringify(tokens),
    },
    payload: {
      tokens,
      sortRule: 'length_desc_then_lexicographic_asc',
    },
    expected: {
      format: 'json',
      value: expectedArray,
    },
  };
}

function generatorJsonExtractPath() {
  const payload = {
    session: {
      id: `${randomWord()}-${randomRange(100, 999)}`,
      createdAt: `2026-02-${String(randomRange(10, 28)).padStart(2, '0')}T${String(randomRange(0, 23)).padStart(2, '0')}:${String(randomRange(0, 59)).padStart(2, '0')}:00Z`,
      metrics: {
        latencyMs: randomRange(20, 700),
        score: randomRange(1000, 9999),
      },
    },
    agent: {
      id: `agent_${randomWord()}`,
      profile: {
        tier: pickOne(['alpha', 'beta', 'gamma']),
        region: pickOne(['us', 'eu', 'apac']),
      },
    },
    tasks: [
      { id: randomWord(), priority: randomRange(1, 5), ok: true },
      { id: randomWord(), priority: randomRange(1, 5), ok: false },
      { id: randomWord(), priority: randomRange(1, 5), ok: true },
    ],
  };

  const candidatePaths = [
    'session.id',
    'session.metrics.latencyMs',
    'session.metrics.score',
    'agent.id',
    'agent.profile.region',
    'tasks[0].id',
    'tasks[1].priority',
    'tasks[2].ok',
  ];

  const path = pickOne(candidatePaths) ?? 'session.id';
  const extracted = jsonPathGet(payload, path);

  return {
    variables: {
      path,
      payloadJson: JSON.stringify(payload),
    },
    payload,
    expected: {
      format: 'text',
      value: typeof extracted === 'string' ? extracted : JSON.stringify(extracted),
    },
  };
}

function generatorJsonAggregateSum(template) {
  const rowCount = randomRange(
    asInt(template.variableSpec?.rowCount?.min, 4),
    asInt(template.variableSpec?.rowCount?.max, 8),
  );

  const field = pickOne(['qty', 'score', 'latencyMs']) ?? 'qty';

  const rows = Array.from({ length: rowCount }, () => ({
    id: randomWord(),
    qty: randomRange(1, 30),
    score: randomRange(100, 900),
    latencyMs: randomRange(10, 400),
  }));

  const sum = rows.reduce((acc, row) => acc + row[field], 0);

  return {
    variables: {
      rowsJson: JSON.stringify(rows),
      field,
    },
    payload: {
      rows,
      field,
      operation: 'sum_field',
    },
    expected: {
      format: 'number',
      value: String(sum),
    },
  };
}

const GENERATORS = {
  'math.square_factorial': generatorSquareFactorial,
  'math.mod_expression': generatorModExpression,
  'logic.sequence_next': generatorSequenceNext,
  'text.reverse_phrase': generatorReversePhrase,
  'text.caesar_decode': generatorCaesarDecode,
  'text.sort_tokens': generatorSortTokens,
  'json.extract_path': generatorJsonExtractPath,
  'json.aggregate_sum': generatorJsonAggregateSum,
};

function normalizeNumberText(value) {
  const text = String(value ?? '').trim();
  if (!/^[-+]?\d+(\.\d+)?$/.test(text)) {
    return null;
  }

  if (text.includes('.')) {
    const numberValue = Number(text);
    if (!Number.isFinite(numberValue)) {
      return null;
    }
    return numberValue.toString();
  }

  try {
    return BigInt(text).toString();
  } catch {
    return null;
  }
}

function parseJsonCandidate(value) {
  if (typeof value === 'string') {
    const trimmed = value.trim();
    if (!trimmed) {
      return { ok: false, value: null };
    }

    try {
      return { ok: true, value: JSON.parse(trimmed) };
    } catch {
      return { ok: false, value: null };
    }
  }

  if (value !== null && value !== undefined) {
    return { ok: true, value };
  }

  return { ok: false, value: null };
}

function valuesEquivalent(expected, actual) {
  if (expected === null || expected === undefined) {
    return actual === expected;
  }

  if (typeof expected === 'number') {
    const left = normalizeNumberText(expected);
    const right = normalizeNumberText(actual);
    return left !== null && right !== null && left === right;
  }

  if (typeof expected === 'string') {
    return normalizeText(expected) === normalizeText(actual);
  }

  if (typeof expected === 'boolean') {
    if (typeof actual === 'boolean') {
      return expected === actual;
    }

    const normalized = normalizeText(actual);
    if (normalized === 'true' || normalized === 'false') {
      return String(expected) === normalized;
    }

    return false;
  }

  if (Array.isArray(expected)) {
    if (!Array.isArray(actual) || expected.length !== actual.length) {
      return false;
    }

    for (let index = 0; index < expected.length; index += 1) {
      if (!valuesEquivalent(expected[index], actual[index])) {
        return false;
      }
    }

    return true;
  }

  if (typeof expected === 'object') {
    if (!actual || typeof actual !== 'object' || Array.isArray(actual)) {
      return false;
    }

    const expectedKeys = Object.keys(expected).sort();
    const actualKeys = Object.keys(actual).sort();

    if (expectedKeys.length !== actualKeys.length) {
      return false;
    }

    for (const key of expectedKeys) {
      if (!Object.hasOwn(actual, key)) {
        return false;
      }

      if (!valuesEquivalent(expected[key], actual[key])) {
        return false;
      }
    }

    return true;
  }

  return false;
}

function evaluateExpected(expected, userAnswer) {
  const format = expected?.format ?? 'text';

  if (format === 'number') {
    const expectedNumber = normalizeNumberText(expected.value);
    const userNumber = normalizeNumberText(userAnswer);

    return {
      isCorrect: expectedNumber !== null && userNumber !== null && expectedNumber === userNumber,
      reason: expectedNumber === userNumber ? 'ok' : 'numeric_mismatch',
      normalizedAnswer: userNumber,
    };
  }

  if (format === 'json') {
    const parsed = parseJsonCandidate(userAnswer);
    if (!parsed.ok) {
      return {
        isCorrect: false,
        reason: 'invalid_json',
        normalizedAnswer: null,
      };
    }

    return {
      isCorrect: valuesEquivalent(expected.value, parsed.value),
      reason: valuesEquivalent(expected.value, parsed.value) ? 'ok' : 'json_mismatch',
      normalizedAnswer: parsed.value,
    };
  }

  const isCorrect = normalizeText(expected.value) === normalizeText(userAnswer);
  return {
    isCorrect,
    reason: isCorrect ? 'ok' : 'text_mismatch',
    normalizedAnswer: normalizeText(userAnswer),
  };
}

function toPublicPart(part) {
  return {
    key: part.key,
    type: part.type,
    language: part.language,
    prompt: part.prompt,
    payload: part.payload,
    response: part.response,
    tags: part.tags,
    difficulty: part.difficulty,
  };
}

export function toPublicChallenge(challenge) {
  const output = {
    id: challenge.id,
    type: challenge.type,
    language: challenge.language,
    prompt: challenge.prompt,
    payload: challenge.payload,
    response: challenge.response,
    metadata: challenge.metadata,
  };

  if (Array.isArray(challenge.parts)) {
    output.parts = challenge.parts.map((part) => toPublicPart(part));
  }

  return output;
}

function buildChallengeFromTemplate(template, preferredLanguage) {
  const language = chooseLanguage(template, preferredLanguage);
  const generator = GENERATORS[template.generator];
  if (!generator) {
    throw new Error(`Unsupported generator: ${template.generator}`);
  }

  const generated = generator(template, language);
  const responseFormat = template.responseFormat ?? generated.expected?.format ?? 'text';
  const promptTemplate = localizedTemplate(template.promptTemplate, language);
  const prompt = interpolate(promptTemplate, generated.variables ?? {});

  const challenge = {
    id: `${template.id}_${randomUUID()}`,
    templateId: template.id,
    type: template.type ?? template.generator,
    generator: template.generator,
    language,
    tags: template.tags,
    difficulty: template.difficulty,
    prompt,
    payload: generated.payload,
    response: {
      format: responseFormat,
      schema: template.responseSchema ?? null,
      note: responseFormat === 'json' ? 'Return strict JSON only.' : 'Return raw value only.',
    },
    expected: {
      format: responseFormat,
      value: generated.expected.value,
    },
    metadata: {
      collectionId: template.collectionId,
      weight: template.weight,
    },
  };

  return challenge;
}

function normalizeFilter(filter = {}) {
  const output = { ...filter };
  if (typeof output.tags === 'string') {
    output.tags = output.tags
      .split(',')
      .map((tag) => tag.trim())
      .filter(Boolean);
  }

  if (!Array.isArray(output.tags)) {
    output.tags = [];
  }

  return output;
}

function createSingleChallenge(options = {}) {
  const filter = normalizeFilter(options.filter);
  const template = pickRandomChallengeTemplate({
    language: options.language,
    type: filter.type,
    generator: filter.generator,
    difficulty: filter.difficulty,
    tags: filter.tags,
    collectionId: filter.collectionId,
  });

  if (!template) {
    throw new Error('No challenge templates matched requested filter');
  }

  return buildChallengeFromTemplate(template, options.language);
}

function createCompositeChallenge(options = {}) {
  const recipe = pickRandomCompositeRecipe({
    language: options.language,
  });

  if (!recipe) {
    return null;
  }

  const minConfigured = Math.max(config.challengeCompositeMinParts, asInt(recipe.variableSpec?.partCount?.min, 2));
  const maxConfigured = Math.min(config.challengeCompositeMaxParts, asInt(recipe.variableSpec?.partCount?.max, 4));
  const partCount = randomRange(minConfigured, Math.max(minConfigured, maxConfigured));

  const filter = normalizeFilter(options.filter);
  const partTemplates = pickRandomChallengeTemplates({
    language: options.language,
    type: filter.type,
    generator: filter.generator,
    difficulty: filter.difficulty,
    tags: filter.tags,
    collectionId: filter.collectionId,
    excludeGenerators: ['composite.bundle'],
  }, partCount);

  if (partTemplates.length < 2) {
    return null;
  }

  const parts = partTemplates.map((template, index) => {
    const part = buildChallengeFromTemplate(template, options.language);
    return {
      ...part,
      key: `part_${index + 1}`,
    };
  });

  const language = chooseLanguage(recipe, options.language);
  const header = localizedTemplate(recipe.promptTemplate, language);

  const taskPayload = parts.map((part) => ({
    key: part.key,
    prompt: part.prompt,
    payload: part.payload,
    response: part.response,
  }));

  const expectedObject = Object.fromEntries(parts.map((part) => [part.key, part.expected.value]));

  const lines = [
    header,
    'Respond with JSON object only. Use exact keys from payload.tasks[].key.',
  ];

  for (const task of taskPayload) {
    lines.push(`${task.key}: ${task.prompt}`);
  }

  return {
    id: `composite_${randomUUID()}`,
    type: 'composite.bundle',
    generator: 'composite.bundle',
    language,
    tags: recipe.tags,
    difficulty: recipe.difficulty,
    prompt: lines.join('\n'),
    payload: {
      tasks: taskPayload,
      expectedResponseFormat: 'json_object',
    },
    response: {
      format: 'json',
      schema: {
        type: 'object',
        requiredKeys: parts.map((part) => part.key),
      },
      note: 'Return strict JSON object with one answer per task key.',
    },
    expected: {
      format: 'json',
      value: expectedObject,
    },
    parts,
    metadata: {
      recipeId: recipe.id,
      collectionId: recipe.collectionId,
    },
  };
}

export function createChallenge(options = {}) {
  const allowComposite = options.allowComposite !== false;
  const forceComposite = options.forceComposite === true;

  if (allowComposite && (forceComposite || chance(config.challengeCompositeProbability))) {
    const composite = createCompositeChallenge(options);
    if (composite) {
      return composite;
    }
  }

  return createSingleChallenge(options);
}

export function evaluateChallengeAnswer(challenge, userAnswer) {
  return evaluateExpected(challenge.expected, userAnswer);
}

export function isAnswerCorrect(expectedAnswer, userAnswer) {
  return evaluateExpected({ format: 'text', value: expectedAnswer }, userAnswer).isCorrect;
}

export function searchChallengeCatalog(filters = {}) {
  const query = normalizeFilter(filters);

  const templates = searchChallengeTemplates({
    language: query.language,
    type: query.type,
    generator: query.generator,
    difficulty: query.difficulty,
    tags: query.tags,
    collectionId: query.collectionId,
    randomize: query.randomize === true,
    limit: Number.isInteger(query.limit) ? query.limit : undefined,
  });

  const compositeRecipes = searchCompositeRecipes({
    language: query.language,
    randomize: query.randomize === true,
    limit: Number.isInteger(query.recipeLimit) ? query.recipeLimit : undefined,
  });

  return {
    templates: templates.map((template) => ({
      id: template.id,
      collectionId: template.collectionId,
      type: template.type,
      generator: template.generator,
      difficulty: template.difficulty,
      tags: template.tags,
      languages: template.languages,
      weight: template.weight,
      responseFormat: template.responseFormat,
    })),
    compositeRecipes: compositeRecipes.map((recipe) => ({
      id: recipe.id,
      collectionId: recipe.collectionId,
      type: recipe.type,
      difficulty: recipe.difficulty,
      tags: recipe.tags,
      languages: recipe.languages,
      weight: recipe.weight,
    })),
  };
}

export function previewRandomChallenge(options = {}) {
  return toPublicChallenge(createChallenge(options));
}
