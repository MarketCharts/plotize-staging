import {mkdir, readFile} from 'node:fs/promises';
import path from 'node:path';
import {parseVideoInput, type VideoInput} from './video-input';

export type RenderPaths = {
  inputPath: string;
  outputPath: string;
};

const largePropsThresholdBytes = 2 * 1024 * 1024;

/** A read-only sandbox has no shared bundle cache or host shared-memory contract. */
export const isolatedRenderArgs = (mode: string | undefined): string[] => (
  mode === '1' ? ['--disable-shared-memory-capture', '--bundle-cache=false'] : []
);

/** Large JSON props overload multiple Remotion pages on local development hosts. */
export const getRenderConcurrency = (inputBytes: number): number | null => (
  inputBytes > largePropsThresholdBytes ? 1 : null
);

const errorMessage = (error: unknown): string => {
  return error instanceof Error ? error.message : String(error);
};

export const resolveRenderPaths = (arguments_: string[], cwd: string): RenderPaths => {
  if (arguments_.length !== 2) {
    throw new Error('Usage: npm run render -- <input-json-path> <output-mp4-path>');
  }

  return {
    inputPath: path.resolve(cwd, arguments_[0]!),
    outputPath: path.resolve(cwd, arguments_[1]!),
  };
};

export const readVideoInput = async (inputPath: string): Promise<VideoInput> => {
  let fileContents: string;

  try {
    fileContents = await readFile(inputPath, 'utf8');
  } catch (error: unknown) {
    const code = typeof error === 'object' && error !== null && 'code' in error ? error.code : undefined;

    if (code === 'ENOENT') {
      throw new Error(`Input JSON file does not exist: ${inputPath}`);
    }

    throw new Error(`Could not read input JSON file ${inputPath}: ${errorMessage(error)}`);
  }

  let data: unknown;
  try {
    data = JSON.parse(fileContents);
  } catch (error: unknown) {
    throw new Error(`Input JSON is malformed: ${inputPath}: ${errorMessage(error)}`);
  }

  try {
    return parseVideoInput(data);
  } catch (error: unknown) {
    throw new Error(`Input JSON validation failed: ${inputPath}: ${errorMessage(error)}`, {cause: error});
  }
};

export const createOutputDirectory = async (outputPath: string): Promise<void> => {
  const outputDirectory = path.dirname(outputPath);

  try {
    await mkdir(outputDirectory, {recursive: true});
  } catch (error: unknown) {
    throw new Error(`Could not create output directory ${outputDirectory}: ${errorMessage(error)}`);
  }
};
