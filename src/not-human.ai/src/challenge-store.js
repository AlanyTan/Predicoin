import { randomInt } from 'node:crypto';
import { readdirSync, readFileSync, statSync, existsSync } from 'node:fs';
import { join } from 'node:path';
import { config } from './config.js';

const cache = {
  fingerprint: '',
  templates: [],
  recipes: [],
};

function clone(value) {
  return JSON.parse(JSON.stringify(value));
}

function filesFingerprint(filePaths) {
  return filePaths
    .map((path) => {
      const stat = statSync(path);
      return `${path}:${stat.mtimeMs}:${stat.size}`;
    })
    .join('|');
}

function listCollectionFiles() {
  if (!existsSync(config.challengeCollectionsDir)) {
    return [];
  }

  return readdirSync(config.challengeCollectionsDir)
    .filter((name) => name.toLowerCase().endsWith('.json'))
    .sort()
    .map((name) => join(config.challengeCollectionsDir, name));
}

function normalizeDocument(doc, collectionId) {
  return {
    ...doc,
    collectionId,
    enabled: doc.enabled !== false,
    weight: Math.max(1, Number.parseInt(doc.weight ?? '1', 10) || 1),
    tags: Array.isArray(doc.tags) ? doc.tags : [],
    languages: Array.isArray(doc.languages) ? doc.languages : ['en'],
    difficulty: doc.difficulty ?? 'medium',
  };
}

function reloadCatalogIfNeeded() {
  const files = listCollectionFiles();
  const fingerprint = filesFingerprint(files);

  if (fingerprint === cache.fingerprint) {
    return;
  }

  const templates = [];
  const recipes = [];

  for (const filePath of files) {
    const raw = JSON.parse(readFileSync(filePath, 'utf8'));
    const collectionId = raw.collectionId ?? 'default';
    const docs = Array.isArray(raw.documents) ? raw.documents : [];

    for (const doc of docs) {
      const normalized = normalizeDocument(doc, collectionId);
      if (normalized.generator === 'composite.bundle' || normalized.type === 'composite.bundle') {
        recipes.push(normalized);
      } else {
        templates.push(normalized);
      }
    }
  }

  cache.fingerprint = fingerprint;
  cache.templates = templates;
  cache.recipes = recipes;
}

function matchesTags(docTags, requiredTags) {
  if (!requiredTags || requiredTags.length === 0) {
    return true;
  }

  const normalizedTags = new Set(docTags.map((tag) => String(tag).toLowerCase()));
  return requiredTags.every((tag) => normalizedTags.has(String(tag).toLowerCase()));
}

function matchesFilter(doc, filters) {
  if (filters.enabledOnly !== false && !doc.enabled) {
    return false;
  }

  if (filters.collectionId && doc.collectionId !== filters.collectionId) {
    return false;
  }

  if (filters.generator && doc.generator !== filters.generator) {
    return false;
  }

  if (filters.type && doc.type !== filters.type) {
    return false;
  }

  if (Array.isArray(filters.excludeIds) && filters.excludeIds.includes(doc.id)) {
    return false;
  }

  if (
    Array.isArray(filters.excludeGenerators)
    && filters.excludeGenerators.includes(doc.generator)
  ) {
    return false;
  }

  if (
    Array.isArray(filters.excludeTypes)
    && filters.excludeTypes.includes(doc.type)
  ) {
    return false;
  }

  if (filters.language && !doc.languages.includes(filters.language)) {
    return false;
  }

  if (filters.difficulty && doc.difficulty !== filters.difficulty) {
    return false;
  }

  if (!matchesTags(doc.tags, filters.tags)) {
    return false;
  }

  return true;
}

function weightedPick(docs) {
  if (docs.length === 0) {
    return null;
  }

  const totalWeight = docs.reduce((sum, doc) => sum + doc.weight, 0);
  let bucket = randomInt(0, totalWeight);

  for (const doc of docs) {
    bucket -= doc.weight;
    if (bucket < 0) {
      return doc;
    }
  }

  return docs[docs.length - 1];
}

function randomizeOrder(docs) {
  const output = docs.slice();
  for (let i = output.length - 1; i > 0; i -= 1) {
    const j = randomInt(0, i + 1);
    const temp = output[i];
    output[i] = output[j];
    output[j] = temp;
  }
  return output;
}

export function listChallengeCatalog() {
  reloadCatalogIfNeeded();

  return {
    templates: clone(cache.templates),
    compositeRecipes: clone(cache.recipes),
  };
}

export function searchChallengeTemplates(filters = {}) {
  reloadCatalogIfNeeded();

  let matched = cache.templates.filter((doc) => matchesFilter(doc, filters));

  if (filters.randomize) {
    matched = randomizeOrder(matched);
  }

  const limit = Number.isInteger(filters.limit) && filters.limit > 0
    ? filters.limit
    : matched.length;

  return clone(matched.slice(0, limit));
}

export function searchCompositeRecipes(filters = {}) {
  reloadCatalogIfNeeded();

  let matched = cache.recipes.filter((doc) => matchesFilter(doc, filters));

  if (filters.randomize) {
    matched = randomizeOrder(matched);
  }

  const limit = Number.isInteger(filters.limit) && filters.limit > 0
    ? filters.limit
    : matched.length;

  return clone(matched.slice(0, limit));
}

export function pickRandomChallengeTemplate(filters = {}) {
  const docs = searchChallengeTemplates(filters);
  return clone(weightedPick(docs));
}

export function pickRandomChallengeTemplates(filters = {}, count = 1) {
  const docs = searchChallengeTemplates(filters);
  const selected = [];
  const mutable = docs.slice();
  const targetCount = Math.max(0, Math.min(count, mutable.length));

  while (selected.length < targetCount) {
    const chosen = weightedPick(mutable);
    if (!chosen) {
      break;
    }

    selected.push(chosen);
    const index = mutable.findIndex((doc) => doc.id === chosen.id);
    if (index >= 0) {
      mutable.splice(index, 1);
    }
  }

  return clone(selected);
}

export function pickRandomCompositeRecipe(filters = {}) {
  const docs = searchCompositeRecipes(filters);
  return clone(weightedPick(docs));
}
