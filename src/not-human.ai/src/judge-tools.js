function asError(message) {
  const error = new Error(message);
  error.code = 'JUDGE_TOOL_ERROR';
  return error;
}

export function judgeEvalExpression(expression) {
  const text = String(expression ?? '').trim();
  if (!text) {
    throw asError('expression is required');
  }

  if (!/^[0-9+\-*/().%\s]+$/.test(text)) {
    throw asError('expression contains unsupported characters');
  }

  // Controlled arithmetic sandbox for deterministic expression evaluation.
  const value = Function(`"use strict"; return (${text});`)();
  if (!Number.isFinite(value)) {
    throw asError('expression result is not finite');
  }

  return {
    expression: text,
    value,
  };
}

function normalizePath(path) {
  return String(path ?? '')
    .trim()
    .replaceAll(/\[(\d+)\]/g, '.$1')
    .split('.')
    .filter(Boolean);
}

export function judgeExtractJsonPath(payload, path) {
  const tokens = normalizePath(path);
  if (tokens.length === 0) {
    throw asError('path is required');
  }

  let current = payload;
  for (const token of tokens) {
    if (current === null || current === undefined || !Object.hasOwn(current, token)) {
      throw asError(`path segment not found: ${token}`);
    }

    current = current[token];
  }

  return {
    path,
    value: current,
  };
}

function caesarShift(text, shift) {
  const a = 'A'.charCodeAt(0);
  const z = 'Z'.charCodeAt(0);

  return String(text)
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

export function judgeTransformText({ operation, text, shift = 0 }) {
  const input = String(text ?? '');

  if (operation === 'reverse') {
    return {
      operation,
      value: input.split('').reverse().join(''),
    };
  }

  if (operation === 'lowercase') {
    return {
      operation,
      value: input.toLowerCase(),
    };
  }

  if (operation === 'uppercase') {
    return {
      operation,
      value: input.toUpperCase(),
    };
  }

  if (operation === 'caesar_decode') {
    const normalizedShift = Number.parseInt(String(shift ?? '0'), 10);
    if (!Number.isFinite(normalizedShift)) {
      throw asError('shift must be an integer');
    }

    return {
      operation,
      value: caesarShift(input.toUpperCase(), -normalizedShift),
    };
  }

  throw asError(`unsupported operation: ${operation}`);
}
