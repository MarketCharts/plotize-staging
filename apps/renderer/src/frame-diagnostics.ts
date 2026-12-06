import {spawn} from 'node:child_process';
import {inflateSync} from 'node:zlib';
import {RenderInternals} from '@remotion/renderer';

const sampleWidth = 32;
const sampleHeight = 32;
const pngSignature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);

const parseHexLuminance = (background: string): number | null => {
  const match = /^#(?:(?<short>[\da-f]{3})|(?<long>[\da-f]{6}))$/i.exec(background.trim());
  if (match == null) return null;
  const hex = match.groups?.short == null
    ? match.groups?.long
    : [...match.groups.short].map((value) => value.repeat(2)).join('');
  if (hex == null) return null;
  const red = Number.parseInt(hex.slice(0, 2), 16);
  const green = Number.parseInt(hex.slice(2, 4), 16);
  const blue = Number.parseInt(hex.slice(4, 6), 16);
  return red * 0.2126 + green * 0.7152 + blue * 0.0722;
};

export const findUnexpectedBlankFrames = (
  frameLuminance: readonly number[],
  expectedBackground: string | readonly string[],
): number[] => {
  const backgrounds = typeof expectedBackground === 'string' ? [expectedBackground] : expectedBackground;
  // A deliberately black profile has no meaningful all-black-frame signal.
  if (!backgrounds.some((color) => (parseHexLuminance(color) ?? 0) > 12)) return [];
  return frameLuminance.flatMap((luminance, index) => {
    if (index === 0 || index === frameLuminance.length - 1) return [];
    const before = frameLuminance[index - 1]!;
    const after = frameLuminance[index + 1]!;
    return luminance <= 8 && before > 20 && after > 20 ? [index] : [];
  });
};

const decodeFrameLuminance = async (mp4Path: string): Promise<number[]> => {
  const ffmpegPath = RenderInternals.getExecutablePath({
    binariesDirectory: null,
    indent: false,
    logLevel: 'error',
    type: 'ffmpeg',
  });
  const child = spawn(ffmpegPath, [
    '-v', 'error', '-i', mp4Path,
    '-vf', `scale=${sampleWidth}:${sampleHeight}:flags=area`,
    '-f', 'image2pipe', '-vcodec', 'png', '-pix_fmt', 'rgb24', 'pipe:1',
  ], {stdio: ['ignore', 'pipe', 'pipe']});
  const chunks: Buffer[] = [];
  let stderr = '';
  child.stdout.on('data', (chunk: Buffer) => chunks.push(chunk));
  child.stderr.on('data', (chunk: Buffer) => { stderr += chunk.toString(); });

  await new Promise<void>((resolve, reject) => {
    child.once('error', reject);
    child.once('close', (code) => {
      if (code === 0) resolve();
      else reject(new Error(stderr.trim() || `FFmpeg exited with code ${code ?? 'unknown'}`));
    });
  });

  const stream = Buffer.concat(chunks);
  const frames: number[] = [];
  let offset = 0;
  while (offset < stream.length) {
    const end = findPngEnd(stream, offset);
    frames.push(getPngLuminance(stream.subarray(offset, end)));
    offset = end;
  }
  return frames;
};

const findPngEnd = (stream: Buffer, offset: number): number => {
  if (!stream.subarray(offset, offset + pngSignature.length).equals(pngSignature)) {
    throw new Error('FFmpeg did not produce a valid PNG frame stream');
  }
  let cursor = offset + pngSignature.length;
  while (cursor + 12 <= stream.length) {
    const length = stream.readUInt32BE(cursor);
    const type = stream.subarray(cursor + 4, cursor + 8).toString('ascii');
    cursor += 12 + length;
    if (type === 'IEND') return cursor;
  }
  throw new Error('FFmpeg produced an incomplete PNG frame stream');
};

const paeth = (left: number, above: number, upperLeft: number): number => {
  const prediction = left + above - upperLeft;
  const leftDistance = Math.abs(prediction - left);
  const aboveDistance = Math.abs(prediction - above);
  const upperLeftDistance = Math.abs(prediction - upperLeft);
  return leftDistance <= aboveDistance && leftDistance <= upperLeftDistance
    ? left
    : aboveDistance <= upperLeftDistance ? above : upperLeft;
};

const getPngLuminance = (png: Buffer): number => {
  let cursor = pngSignature.length;
  let width = 0;
  let height = 0;
  let channels = 0;
  const idat: Buffer[] = [];
  while (cursor + 12 <= png.length) {
    const length = png.readUInt32BE(cursor);
    const type = png.subarray(cursor + 4, cursor + 8).toString('ascii');
    const data = png.subarray(cursor + 8, cursor + 8 + length);
    if (type === 'IHDR') {
      width = data.readUInt32BE(0);
      height = data.readUInt32BE(4);
      const bitDepth = data[8]!;
      const colorType = data[9]!;
      if (bitDepth !== 8 || (colorType !== 2 && colorType !== 6)) {
        throw new Error('Unexpected PNG format in frame diagnostics');
      }
      channels = colorType === 6 ? 4 : 3;
    } else if (type === 'IDAT') {
      idat.push(data);
    }
    cursor += 12 + length;
  }
  if (width === 0 || height === 0 || channels === 0) throw new Error('PNG frame has no image data');
  const bytesPerRow = width * channels;
  const pixels = inflateSync(Buffer.concat(idat));
  let sourceOffset = 0;
  let total = 0;
  let previous = Buffer.alloc(bytesPerRow);
  for (let row = 0; row < height; row += 1) {
    const filter = pixels[sourceOffset++]!;
    const current = Buffer.from(pixels.subarray(sourceOffset, sourceOffset + bytesPerRow));
    sourceOffset += bytesPerRow;
    for (let index = 0; index < bytesPerRow; index += 1) {
      const left = index >= channels ? current[index - channels]! : 0;
      const above = previous[index]!;
      const upperLeft = index >= channels ? previous[index - channels]! : 0;
      if (filter === 1) current[index] = (current[index]! + left) & 255;
      else if (filter === 2) current[index] = (current[index]! + above) & 255;
      else if (filter === 3) current[index] = (current[index]! + Math.floor((left + above) / 2)) & 255;
      else if (filter === 4) current[index] = (current[index]! + paeth(left, above, upperLeft)) & 255;
    }
    for (let index = 0; index < bytesPerRow; index += channels) {
      total += current[index]! * 0.2126 + current[index + 1]! * 0.7152 + current[index + 2]! * 0.0722;
    }
    previous = current;
  }
  return total / (width * height);
};

/** Fails a completed render when an isolated black frame corrupts a light design. */
export const detectUnexpectedBlankFrames = async (
  mp4Path: string,
  expectedBackground: string | readonly string[],
): Promise<number[]> => findUnexpectedBlankFrames(await decodeFrameLuminance(mp4Path), expectedBackground);
