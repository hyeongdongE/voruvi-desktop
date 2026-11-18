"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.TextDiffLimitError = exports.TEXT_DIFF_LIMITS = void 0;
exports.countText = countText;
exports.cleanText = cleanText;
exports.diffLines = diffLines;
exports.TEXT_DIFF_LIMITS = {
    maxBytesPerSide: 1_048_576,
    maxLinesPerSide: 5_000,
    maxMatrixCells: 2_000_000,
};
class TextDiffLimitError extends Error {
    code;
    constructor(code) {
        super(code);
        this.code = code;
        this.name = 'TextDiffLimitError';
    }
}
exports.TextDiffLimitError = TextDiffLimitError;
const graphemeSegmenter = new Intl.Segmenter('ko', { granularity: 'grapheme' });
function countText(text) {
    return {
        graphemes: text === '' ? 0 : Array.from(graphemeSegmenter.segment(text)).length,
        codePoints: Array.from(text).length,
        bytes: new TextEncoder().encode(text).byteLength,
        lines: text === '' ? 0 : text.split(/\r\n|\r|\n/u).length,
    };
}
function cleanText(input, options) {
    let output = options.normalizeLineEndings ? input.replace(/\r\n?|\u2028|\u2029/gu, '\n') : input;
    if (options.trimTrailingWhitespace)
        output = output.replace(/[\t ]+(?=\n|$)/gu, '');
    if (options.collapseBlankLines)
        output = output.replace(/\n{3,}/gu, '\n\n');
    if (options.removeDuplicateLines && output !== '') {
        const hasFinalLineBreak = output.endsWith('\n');
        const lines = output.split('\n');
        if (hasFinalLineBreak)
            lines.pop();
        const seen = new Set();
        const unique = lines.filter((line) => {
            if (line === '')
                return true;
            if (seen.has(line))
                return false;
            seen.add(line);
            return true;
        });
        output = unique.join('\n') + (hasFinalLineBreak ? '\n' : '');
    }
    return output;
}
function diffLines(before, after) {
    const encoder = new TextEncoder();
    if (encoder.encode(before).byteLength > exports.TEXT_DIFF_LIMITS.maxBytesPerSide || encoder.encode(after).byteLength > exports.TEXT_DIFF_LIMITS.maxBytesPerSide) {
        throw new TextDiffLimitError('INPUT_BYTES');
    }
    const left = before === '' ? [] : before.replace(/\r\n?/gu, '\n').split('\n');
    const right = after === '' ? [] : after.replace(/\r\n?/gu, '\n').split('\n');
    if (left.length > exports.TEXT_DIFF_LIMITS.maxLinesPerSide || right.length > exports.TEXT_DIFF_LIMITS.maxLinesPerSide) {
        throw new TextDiffLimitError('LINE_COUNT');
    }
    if ((left.length + 1) * (right.length + 1) > exports.TEXT_DIFF_LIMITS.maxMatrixCells) {
        throw new TextDiffLimitError('CELL_COUNT');
    }
    const lengths = Array.from({ length: left.length + 1 }, () => Array(right.length + 1).fill(0));
    for (let leftIndex = left.length - 1; leftIndex >= 0; leftIndex -= 1) {
        for (let rightIndex = right.length - 1; rightIndex >= 0; rightIndex -= 1) {
            lengths[leftIndex][rightIndex] = left[leftIndex] === right[rightIndex]
                ? lengths[leftIndex + 1][rightIndex + 1] + 1
                : Math.max(lengths[leftIndex + 1][rightIndex], lengths[leftIndex][rightIndex + 1]);
        }
    }
    const result = [];
    let leftIndex = 0;
    let rightIndex = 0;
    while (leftIndex < left.length || rightIndex < right.length) {
        if (leftIndex < left.length && rightIndex < right.length && left[leftIndex] === right[rightIndex]) {
            result.push({ type: 'unchanged', text: left[leftIndex], beforeLine: leftIndex + 1, afterLine: rightIndex + 1 });
            leftIndex += 1;
            rightIndex += 1;
        }
        else if (leftIndex < left.length && (rightIndex >= right.length || lengths[leftIndex + 1][rightIndex] >= lengths[leftIndex][rightIndex + 1])) {
            result.push({ type: 'removed', text: left[leftIndex], beforeLine: leftIndex + 1 });
            leftIndex += 1;
        }
        else {
            result.push({ type: 'added', text: right[rightIndex], afterLine: rightIndex + 1 });
            rightIndex += 1;
        }
    }
    return result;
}
