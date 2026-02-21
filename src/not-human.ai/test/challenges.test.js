import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createChallenge,
  evaluateChallengeAnswer,
  isAnswerCorrect,
  searchChallengeCatalog,
  toPublicChallenge,
} from '../src/challenges.js';

test('answer normalization handles case and spacing', () => {
  assert.equal(isAnswerCorrect('Hello   WORLD', ' hello world '), true);
  assert.equal(isAnswerCorrect('720', '721'), false);
});

test('createChallenge returns dynamic challenge payload', () => {
  const challenge = createChallenge();
  assert.equal(typeof challenge.id, 'string');
  assert.equal(typeof challenge.type, 'string');
  assert.equal(typeof challenge.language, 'string');
  assert.equal(typeof challenge.prompt, 'string');
  assert.equal(typeof challenge.expected.format, 'string');
  assert.notEqual(challenge.expected.value, undefined);
  assert.equal(typeof challenge.response.format, 'string');
});

test('toPublicChallenge omits expected answer', () => {
  const challenge = createChallenge();
  const publicChallenge = toPublicChallenge(challenge);
  assert.equal(publicChallenge.expected, undefined);
  assert.equal(typeof publicChallenge.prompt, 'string');
});

test('evaluateChallengeAnswer supports json payload answers', () => {
  const challenge = createChallenge({
    filter: { type: 'text.sort_tokens' },
    allowComposite: false,
  });

  const correct = evaluateChallengeAnswer(challenge, JSON.stringify(challenge.expected.value));
  assert.equal(correct.isCorrect, true);

  const incorrect = evaluateChallengeAnswer(challenge, JSON.stringify(['wrong']));
  assert.equal(incorrect.isCorrect, false);
});

test('searchChallengeCatalog returns templates and recipes', () => {
  const result = searchChallengeCatalog({ limit: 5, recipeLimit: 3 });
  assert.equal(Array.isArray(result.templates), true);
  assert.equal(Array.isArray(result.compositeRecipes), true);
  assert.equal(result.templates.length > 0, true);
  assert.equal(result.compositeRecipes.length > 0, true);
});

test('createChallenge can build composite bundles', () => {
  const challenge = createChallenge({ forceComposite: true });
  assert.equal(challenge.type, 'composite.bundle');
  assert.equal(Array.isArray(challenge.parts), true);
  assert.equal(challenge.parts.length >= 2, true);
  assert.equal(challenge.expected.format, 'json');
});
