// XVideo Helper — 纯前端无损 MP4 (ISOBMFF) 音视频合轨引擎
// 适用于将 YouTube 分离的 MP4 视频轨与 M4A 音频轨（标准 ftyp+moov+mdat）无损封装为单文件 MP4，零重编码。

function readU32(bytes, offset) {
    return (
        ((bytes[offset] << 24) |
            (bytes[offset + 1] << 16) |
            (bytes[offset + 2] << 8) |
            bytes[offset + 3]) >>>
        0
    );
}

function readU64(bytes, offset) {
    const hi = readU32(bytes, offset);
    const lo = readU32(bytes, offset + 4);
    return hi * 4294967296 + lo;
}

function writeU32(bytes, offset, value) {
    bytes[offset] = (value >>> 24) & 0xff;
    bytes[offset + 1] = (value >>> 16) & 0xff;
    bytes[offset + 2] = (value >>> 8) & 0xff;
    bytes[offset + 3] = value & 0xff;
}

function writeU64(bytes, offset, value) {
    const hi = Math.floor(value / 4294967296);
    const lo = value >>> 0;
    writeU32(bytes, offset, hi);
    writeU32(bytes, offset + 4, lo);
}

function readType(bytes, offset) {
    return String.fromCharCode(
        bytes[offset],
        bytes[offset + 1],
        bytes[offset + 2],
        bytes[offset + 3]
    );
}

function parseBoxes(bytes, start = 0, end = bytes.length) {
    const boxes = [];
    let pos = start;
    while (pos + 8 <= end) {
        let size = readU32(bytes, pos);
        const type = readType(bytes, pos + 4);
        let headerSize = 8;
        if (size === 1) {
            if (pos + 16 > end) break;
            size = readU64(bytes, pos + 8);
            headerSize = 16;
        } else if (size === 0) {
            size = end - pos;
        }
        if (size < headerSize || pos + size > end) break;
        boxes.push({ type, start: pos, end: pos + size, size, headerSize });
        pos += size;
    }
    return boxes;
}

function makeBox(type, parts) {
    let payloadLen = 0;
    for (const p of parts) payloadLen += p.length;
    const total = 8 + payloadLen;
    const out = new Uint8Array(total);
    writeU32(out, 0, total);
    out[4] = type.charCodeAt(0);
    out[5] = type.charCodeAt(1);
    out[6] = type.charCodeAt(2);
    out[7] = type.charCodeAt(3);
    let cursor = 8;
    for (const p of parts) {
        out.set(p, cursor);
        cursor += p.length;
    }
    return out;
}

const CONTAINER_BOXES = new Set(['moov', 'trak', 'mdia', 'minf', 'stbl', 'edts']);

/**
 * 递归重写指定 trak 内部的 track_ID 与 stco/co64 偏移量（delta）
 */
function cloneAndPatchBox(srcBytes, box, deltaOffset, newTrackId) {
    if (CONTAINER_BOXES.has(box.type)) {
        const children = parseBoxes(srcBytes, box.start + box.headerSize, box.end);
        const patched = children.map((child) =>
            cloneAndPatchBox(srcBytes, child, deltaOffset, newTrackId)
        );
        return makeBox(box.type, patched);
    }

    const copy = srcBytes.slice(box.start, box.end);

    if (box.type === 'tkhd' && newTrackId != null) {
        const version = copy[box.headerSize];
        // version 0: 4(ver+flags) + 4(creation) + 4(mod) = 12 -> track_ID at +12
        // version 1: 4(ver+flags) + 8(creation) + 8(mod) = 20 -> track_ID at +20
        const idOffset = box.headerSize + (version === 1 ? 20 : 12);
        if (idOffset + 4 <= copy.length) {
            writeU32(copy, idOffset, newTrackId);
        }
        return copy;
    }

    if (box.type === 'stco') {
        const count = readU32(copy, box.headerSize + 4);
        let pos = box.headerSize + 8;
        // 检查是否需要升级为 co64（防止偏移量超过 32 位上限）
        let needs64 = false;
        for (let i = 0; i < count; i++) {
            const nextVal = readU32(copy, pos + i * 4) + deltaOffset;
            if (nextVal > 0xffffffff) {
                needs64 = true;
                break;
            }
        }
        if (!needs64) {
            for (let i = 0; i < count; i++) {
                const nextVal = readU32(copy, pos + i * 4) + deltaOffset;
                writeU32(copy, pos + i * 4, nextVal);
            }
            return copy;
        }
        const payload = new Uint8Array(8 + count * 8);
        payload.set(copy.slice(box.headerSize, box.headerSize + 8), 0);
        for (let i = 0; i < count; i++) {
            const nextVal = readU32(copy, pos + i * 4) + deltaOffset;
            writeU64(payload, 8 + i * 8, nextVal);
        }
        return makeBox('co64', [payload]);
    }

    if (box.type === 'co64') {
        const count = readU32(copy, box.headerSize + 4);
        let pos = box.headerSize + 8;
        for (let i = 0; i < count; i++) {
            const nextVal = readU64(copy, pos + i * 8) + deltaOffset;
            writeU64(copy, pos + i * 8, nextVal);
        }
        return copy;
    }

    return copy;
}

function getMvhdDuration(bytes, mvhdBox) {
    const version = bytes[mvhdBox.start + mvhdBox.headerSize];
    if (version === 1) {
        const timescale = readU32(bytes, mvhdBox.start + mvhdBox.headerSize + 20);
        const duration = readU64(bytes, mvhdBox.start + mvhdBox.headerSize + 24);
        return { timescale, duration };
    }
    const timescale = readU32(bytes, mvhdBox.start + mvhdBox.headerSize + 12);
    const duration = readU32(bytes, mvhdBox.start + mvhdBox.headerSize + 16);
    return { timescale, duration };
}

function patchMvhd(bytes, mvhdBox, maxSeconds) {
    const copy = bytes.slice(mvhdBox.start, mvhdBox.end);
    const version = copy[mvhdBox.headerSize];
    if (version === 1) {
        const timescale = readU32(copy, mvhdBox.headerSize + 20) || 1000;
        const dur = Math.round(maxSeconds * timescale);
        writeU64(copy, mvhdBox.headerSize + 24, dur);
        // next_track_ID 在 mvhd 末尾最后 4 字节
        writeU32(copy, copy.length - 4, 3);
    } else {
        const timescale = readU32(copy, mvhdBox.headerSize + 12) || 1000;
        const dur = Math.min(0xffffffff, Math.round(maxSeconds * timescale));
        writeU32(copy, mvhdBox.headerSize + 16, dur);
        writeU32(copy, copy.length - 4, 3);
    }
    return copy;
}

/**
 * 将单轨视频 MP4 与单轨音频 M4A 无损合轨为完整 MP4 Uint8Array
 * 若遇到分片流（含 moof/mvex）则抛出明确错误，由上层走分轨下载回退。
 */
export function remuxMp4VideoAndAudio(videoBytes, audioBytes) {
    const vBoxes = parseBoxes(videoBytes);
    const aBoxes = parseBoxes(audioBytes);

    if (vBoxes.some((b) => b.type === 'moof') || aBoxes.some((b) => b.type === 'moof')) {
        throw new Error('FRAGMENTED_MP4_UNSUPPORTED');
    }

    const vFtyp = vBoxes.find((b) => b.type === 'ftyp');
    const vMoov = vBoxes.find((b) => b.type === 'moov');
    const vMdat = vBoxes.find((b) => b.type === 'mdat');
    const aMoov = aBoxes.find((b) => b.type === 'moov');
    const aMdat = aBoxes.find((b) => b.type === 'mdat');

    if (!vFtyp || !vMoov || !vMdat || !aMoov || !aMdat) {
        throw new Error('INVALID_MP4_STRUCTURE');
    }

    const vMoovChildren = parseBoxes(videoBytes, vMoov.start + vMoov.headerSize, vMoov.end);
    const aMoovChildren = parseBoxes(audioBytes, aMoov.start + aMoov.headerSize, aMoov.end);

    const vMvhd = vMoovChildren.find((b) => b.type === 'mvhd');
    const aMvhd = aMoovChildren.find((b) => b.type === 'mvhd');
    const vTrak = vMoovChildren.find((b) => b.type === 'trak');
    const aTrak = aMoovChildren.find((b) => b.type === 'trak');

    if (!vMvhd || !vTrak || !aTrak) {
        throw new Error('MISSING_TRACK_ATOMS');
    }

    const vDur = getMvhdDuration(videoBytes, vMvhd);
    const aDur = aMvhd ? getMvhdDuration(audioBytes, aMvhd) : { timescale: 1000, duration: 0 };
    const vSec = vDur.timescale ? vDur.duration / vDur.timescale : 0;
    const aSec = aDur.timescale ? aDur.duration / aDur.timescale : 0;
    const maxSec = Math.max(vSec, aSec);

    const ftypChunk = videoBytes.slice(vFtyp.start, vFtyp.end);
    const mvhdChunk = patchMvhd(videoBytes, vMvhd, maxSec);

    // 两次迭代收敛最终 moov 长度（首次用 0 偏移估算 moov 大小，二次写入精确偏移）
    let moovBytes = makeBox('moov', [
        mvhdChunk,
        cloneAndPatchBox(videoBytes, vTrak, 0, 1),
        cloneAndPatchBox(audioBytes, aTrak, 0, 2),
    ]);

    for (let pass = 0; pass < 2; pass++) {
        const newVMdatStart = ftypChunk.length + moovBytes.length;
        const vDelta = newVMdatStart - vMdat.start;
        const newAMdatStart = newVMdatStart + vMdat.size;
        const aDelta = newAMdatStart - aMdat.start;

        const nextMoov = makeBox('moov', [
            mvhdChunk,
            cloneAndPatchBox(videoBytes, vTrak, vDelta, 1),
            cloneAndPatchBox(audioBytes, aTrak, aDelta, 2),
        ]);
        const converged = nextMoov.length === moovBytes.length;
        moovBytes = nextMoov;
        if (converged) break;
    }

    const vMdatChunk = videoBytes.slice(vMdat.start, vMdat.end);
    const aMdatChunk = audioBytes.slice(aMdat.start, aMdat.end);
    const output = new Uint8Array(
        ftypChunk.length + moovBytes.length + vMdatChunk.length + aMdatChunk.length
    );

    let offset = 0;
    output.set(ftypChunk, offset);
    offset += ftypChunk.length;
    output.set(moovBytes, offset);
    offset += moovBytes.length;
    output.set(vMdatChunk, offset);
    offset += vMdatChunk.length;
    output.set(aMdatChunk, offset);
    return output;
}
