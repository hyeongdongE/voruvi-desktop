"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.PagePlanHistory = exports.PdfToolError = void 0;
exports.mergePdfs = mergePdfs;
exports.parsePageRanges = parsePageRanges;
exports.splitPdfByRanges = splitPdfByRanges;
exports.inspectPdfPages = inspectPdfPages;
exports.buildPdfFromPagePlan = buildPdfFromPagePlan;
exports.createPdfFromImages = createPdfFromImages;
const pdf_lib_1 = require("./pdf-lib.cjs");
class PdfToolError extends Error {
    code;
    inputIndex;
    constructor(code, message, inputIndex) {
        super(message);
        this.code = code;
        this.inputIndex = inputIndex;
        this.name = 'PdfToolError';
    }
}
exports.PdfToolError = PdfToolError;
function hasPdfHeader(bytes) {
    return bytes.length >= 5 && bytes[0] === 0x25 && bytes[1] === 0x50 && bytes[2] === 0x44 && bytes[3] === 0x46 && bytes[4] === 0x2d;
}
function includesAscii(bytes, text) {
    const expected = new TextEncoder().encode(text);
    outer: for (let start = 0; start <= bytes.length - expected.length; start += 1) {
        for (let offset = 0; offset < expected.length; offset += 1) {
            if (bytes[start + offset] !== expected[offset])
                continue outer;
        }
        return true;
    }
    return false;
}
async function loadInput(bytes, inputIndex) {
    const copy = bytes.slice();
    if (!hasPdfHeader(copy)) {
        throw new PdfToolError('INVALID_PDF', 'PDF 구조를 읽을 수 없습니다.', inputIndex);
    }
    if (includesAscii(copy, '/ByteRange') && (includesAscii(copy, '/Type /Sig') || includesAscii(copy, '/FT /Sig'))) {
        throw new PdfToolError('SIGNED_PDF_UNSUPPORTED', '전자서명 유효성을 보존할 수 있는 PDF 편집은 현재 지원하지 않습니다.', inputIndex);
    }
    try {
        const document = await pdf_lib_1.PDFDocument.load(copy, { updateMetadata: false });
        if (document.catalog.AcroForm()) {
            throw new PdfToolError('FORM_PDF_UNSUPPORTED', '대화형 양식을 보존하는 PDF 편집은 현재 지원하지 않습니다.', inputIndex);
        }
        return document;
    }
    catch (error) {
        if (error instanceof PdfToolError)
            throw error;
        if (error instanceof pdf_lib_1.EncryptedPDFError || /encrypted/iu.test(error instanceof Error ? error.message : String(error))) {
            throw new PdfToolError('ENCRYPTED_PDF_UNSUPPORTED', '암호가 설정된 PDF는 현재 지원하지 않습니다.', inputIndex);
        }
        throw new PdfToolError('INVALID_PDF', 'PDF 구조를 읽을 수 없습니다.', inputIndex);
    }
}
async function mergePdfs(inputs, options = {}) {
    if (inputs.length === 0) {
        throw new PdfToolError('NO_INPUT', '합칠 PDF가 없습니다.', null);
    }
    const output = await pdf_lib_1.PDFDocument.create();
    let pageCount = 0;
    for (let inputIndex = 0; inputIndex < inputs.length; inputIndex += 1) {
        const source = await loadInput(inputs[inputIndex], inputIndex);
        if (pageCount + source.getPageCount() > (options.maxPages ?? Number.POSITIVE_INFINITY)) {
            throw new PdfToolError('PAGE_LIMIT', 'PDF 페이지 합계가 보호 한도를 넘습니다.', inputIndex);
        }
        const pages = await output.copyPages(source, source.getPageIndices());
        for (const page of pages)
            output.addPage(page);
        pageCount += pages.length;
    }
    const bytes = await output.save({ useObjectStreams: false, addDefaultPage: false });
    return { bytes, pageCount };
}
function parsePageRanges(expression, pageCount) {
    if (!Number.isInteger(pageCount) || pageCount < 1) {
        throw new PdfToolError('INVALID_PAGE_RANGE', 'Invalid page range: page count must be positive.', null);
    }
    const tokens = expression.split(',').map((token) => token.trim());
    if (tokens.length === 0 || tokens.some((token) => !/^\d+(?:-\d+)?$/u.test(token))) {
        throw new PdfToolError('INVALID_PAGE_RANGE', 'Invalid page range expression.', null);
    }
    const result = [];
    const seen = new Set();
    for (const token of tokens) {
        const [startText, endText = startText] = token.split('-');
        const start = Number(startText);
        const end = Number(endText);
        if (start < 1 || end < start || end > pageCount) {
            throw new PdfToolError('INVALID_PAGE_RANGE', `Invalid page range token: ${token}`, null);
        }
        for (let page = start; page <= end; page += 1) {
            const index = page - 1;
            if (seen.has(index)) {
                throw new PdfToolError('INVALID_PAGE_RANGE', `Invalid page range duplicate: ${page}`, null);
            }
            seen.add(index);
            result.push(index);
        }
    }
    return result;
}
async function splitPdfByRanges(bytes, ranges) {
    if (ranges.length === 0)
        throw new PdfToolError('INVALID_PAGE_RANGE', 'Invalid page range: no output groups.', null);
    const source = await loadInput(bytes, 0);
    const groups = ranges.map((range) => parsePageRanges(range, source.getPageCount()));
    return Promise.all(groups.map(async (indices) => {
        const output = await pdf_lib_1.PDFDocument.create();
        const pages = await output.copyPages(source, indices);
        pages.forEach((page) => output.addPage(page));
        return output.save({ useObjectStreams: false, addDefaultPage: false });
    }));
}
async function inspectPdfPages(bytes) {
    const source = await loadInput(bytes, 0);
    return source.getPages().map((page, sourceIndex) => ({
        sourceIndex,
        width: page.getWidth(),
        height: page.getHeight(),
        rotation: page.getRotation().angle,
    }));
}
function clonePlan(plan) {
    return plan.map((entry) => ({ ...entry }));
}
class PagePlanHistory {
    snapshots;
    constructor(pageCount) {
        if (!Number.isInteger(pageCount) || pageCount < 1)
            throw new PdfToolError('INVALID_PAGE_PLAN', 'Page plan requires at least one page.', null);
        this.snapshots = [Array.from({ length: pageCount }, (_, sourceIndex) => ({ sourceIndex, rotation: 0 }))];
    }
    current() {
        return clonePlan(this.snapshots[this.snapshots.length - 1]);
    }
    canUndo() {
        return this.snapshots.length > 1;
    }
    remove(index) {
        const next = this.current();
        if (!Number.isInteger(index) || index < 0 || index >= next.length || next.length === 1)
            throw new PdfToolError('INVALID_PAGE_PLAN', 'Cannot remove this page.', null);
        next.splice(index, 1);
        this.snapshots.push(next);
    }
    move(from, to) {
        const next = this.current();
        if (![from, to].every((index) => Number.isInteger(index) && index >= 0 && index < next.length))
            throw new PdfToolError('INVALID_PAGE_PLAN', 'Cannot move this page.', null);
        const [entry] = next.splice(from, 1);
        next.splice(to, 0, entry);
        this.snapshots.push(next);
    }
    rotate(index, delta) {
        const next = this.current();
        if (!Number.isInteger(index) || index < 0 || index >= next.length || ![90, -90, 180].includes(delta))
            throw new PdfToolError('INVALID_PAGE_PLAN', 'Cannot rotate this page.', null);
        const rotation = ((next[index].rotation + delta) % 360 + 360) % 360;
        next[index] = { ...next[index], rotation };
        this.snapshots.push(next);
    }
    undo() {
        if (this.snapshots.length === 1)
            return false;
        this.snapshots.pop();
        return true;
    }
}
exports.PagePlanHistory = PagePlanHistory;
async function buildPdfFromPagePlan(bytes, plan) {
    const source = await loadInput(bytes, 0);
    if (plan.length === 0 || plan.some((entry) => !Number.isInteger(entry.sourceIndex) || entry.sourceIndex < 0 || entry.sourceIndex >= source.getPageCount())) {
        throw new PdfToolError('INVALID_PAGE_PLAN', 'Page plan contains an invalid source page.', null);
    }
    const output = await pdf_lib_1.PDFDocument.create();
    for (const entry of plan) {
        const [page] = await output.copyPages(source, [entry.sourceIndex]);
        page.setRotation((0, pdf_lib_1.degrees)((page.getRotation().angle + entry.rotation) % 360));
        output.addPage(page);
    }
    return output.save({ useObjectStreams: false, addDefaultPage: false });
}
const pageSizes = {
    a4: [595.28, 841.89],
    letter: [612, 792],
};
async function createPdfFromImages(inputs, options) {
    if (inputs.length === 0)
        throw new PdfToolError('NO_INPUT', 'PDF로 만들 이미지가 없습니다.', null);
    if (!Number.isFinite(options.marginPoints) || options.marginPoints < 0)
        throw new PdfToolError('INVALID_LAYOUT', 'Invalid margin.', null);
    const baseSize = pageSizes[options.pageSize];
    const [pageWidth, pageHeight] = options.orientation === 'portrait' ? baseSize : [baseSize[1], baseSize[0]];
    if (options.marginPoints * 2 >= pageWidth || options.marginPoints * 2 >= pageHeight)
        throw new PdfToolError('INVALID_LAYOUT', 'Invalid margin for page size.', null);
    const document = await pdf_lib_1.PDFDocument.create();
    const layouts = [];
    for (let inputIndex = 0; inputIndex < inputs.length; inputIndex += 1) {
        const input = inputs[inputIndex];
        let image;
        try {
            image = input.mimeType === 'image/png'
                ? await document.embedPng(input.bytes.slice())
                : await document.embedJpg(input.bytes.slice());
        }
        catch {
            throw new PdfToolError('INVALID_IMAGE', '이미지 구조를 읽을 수 없습니다.', inputIndex);
        }
        const availableWidth = pageWidth - options.marginPoints * 2;
        const availableHeight = pageHeight - options.marginPoints * 2;
        const scale = Math.min(availableWidth / image.width, availableHeight / image.height);
        const width = image.width * scale;
        const height = image.height * scale;
        const x = (pageWidth - width) / 2;
        const y = (pageHeight - height) / 2;
        const page = document.addPage([pageWidth, pageHeight]);
        page.drawRectangle({ x: 0, y: 0, width: pageWidth, height: pageHeight, color: (0, pdf_lib_1.rgb)(1, 1, 1) });
        page.drawImage(image, { x, y, width, height });
        layouts.push({ pageWidth, pageHeight, x, y, width, height });
    }
    const bytes = await document.save({ useObjectStreams: false, addDefaultPage: false });
    return { bytes, pageCount: inputs.length, layouts };
}
