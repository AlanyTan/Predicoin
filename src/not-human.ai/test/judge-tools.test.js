import test from 'node:test';
import assert from 'node:assert/strict';
import {
  judgeEvalExpression,
  judgeExtractJsonPath,
  judgeTransformText,
} from '../src/judge-tools.js';

test('judgeEvalExpression evaluates constrained arithmetic', () => {
  const result = judgeEvalExpression('(12 * 7 + 5) % 13');
  assert.equal(result.value, 11);
});

test('judgeExtractJsonPath supports dot and bracket segments', () => {
  const payload = {
    user: {
      profile: {
        id: 'abc',
      },
    },
    rows: [
      { score: 10 },
      { score: 20 },
    ],
  };

  const one = judgeExtractJsonPath(payload, 'user.profile.id');
  assert.equal(one.value, 'abc');

  const two = judgeExtractJsonPath(payload, 'rows[1].score');
  assert.equal(two.value, 20);
});

test('judgeTransformText handles reverse and caesar decode', () => {
  const reverse = judgeTransformText({ operation: 'reverse', text: 'abc' });
  assert.equal(reverse.value, 'cba');

  const caesar = judgeTransformText({ operation: 'caesar_decode', text: 'KHOOR', shift: 3 });
  assert.equal(caesar.value, 'HELLO');
});
