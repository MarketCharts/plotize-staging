import {spawn} from 'node:child_process';
import {access, stat} from 'node:fs/promises';
import path from 'node:path';
import {detectUnexpectedBlankFrames} from './frame-diagnostics';
import {createOutputDirectory, getRenderConcurrency, isolatedRenderArgs, readVideoInput, resolveRenderPaths} from './render-workflow';
import {safeVideoInputIssues} from './video-input';
import {ZodError} from 'zod';

const getRemotionCliPath = (): string => {
  return path.join(process.cwd(), 'node_modules', '@remotion', 'cli', 'remotion-cli.js');
};

const renderComposition = async (inputPath: string, outputPath: string, concurrency: number | null): Promise<void> => {
  const composition = process.env.PLOTIZE_HOSTED_WATERMARK === '1'
    ? 'PlotizeHostedFree' : 'PlotizeShort';
  const args = [getRemotionCliPath(), 'render', 'src/index.ts', composition, outputPath, `--props=${inputPath}`];
  if (concurrency != null) args.push(`--concurrency=${concurrency}`);
  args.push(...isolatedRenderArgs(process.env.PLOTIZE_RENDER_ISOLATED));
  const child = spawn(
    process.execPath,
    args,
    {cwd: process.cwd(), stdio: 'inherit'},
  );

  await new Promise<void>((resolve, reject) => {
    child.once('error', (error) => {
      reject(new Error(`Could not start Remotion rendering: ${error.message}`));
    });
    child.once('close', (exitCode) => {
      if (exitCode === 0) {
        resolve();
        return;
      }

      reject(new Error(`Remotion rendering failed with exit code ${exitCode ?? 'unknown'}`));
    });
  });
};

let failureExit = 31;

const main = async (): Promise<void> => {
  const {inputPath, outputPath} = resolveRenderPaths(process.argv.slice(2), process.cwd());
  const videoInput = await readVideoInput(inputPath);
  failureExit = 32;
  await createOutputDirectory(outputPath);
  const inputBytes = (await stat(inputPath)).size;
  const configured = process.env.PLOTIZE_RENDER_CONCURRENCY;
  const concurrency = configured == null ? getRenderConcurrency(inputBytes) : Number(configured);
  if (concurrency != null && (!Number.isInteger(concurrency) || concurrency < 1 || concurrency > 16)) {
    throw new Error('Invalid render concurrency');
  }
  failureExit = 33;
  await access(getRemotionCliPath());
  failureExit = 34;
  await renderComposition(inputPath, outputPath, concurrency);
  const background = videoInput.visual_spec?.background_gradient?.stops.map((stop) => stop.color)
    ?? videoInput.design_profile.background;
  failureExit = 35;
  const blankFrames = await detectUnexpectedBlankFrames(outputPath, background);
  if (blankFrames.length > 0) {
    failureExit = 36;
    throw new Error(`Rendered MP4 contains unexpected blank frames: ${blankFrames.join(', ')}`);
  }
};

main().catch((error: unknown) => {
  const message = error instanceof Error ? error.message : String(error);
  console.error(`Render failed: ${message}`);
  if (failureExit === 31 && error instanceof Error && error.cause instanceof Error && error.cause.cause instanceof ZodError) {
    console.error(`PLOTIZE_INPUT_ISSUES=${safeVideoInputIssues(error.cause.cause).join(',')}`);
  }
  process.exitCode = failureExit;
});
