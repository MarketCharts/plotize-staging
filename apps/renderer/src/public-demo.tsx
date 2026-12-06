import {Player, type PlayerRef} from '@remotion/player';
import {useEffect, useMemo, useRef, useState} from 'react';
import {createRoot} from 'react-dom/client';
import {DataReelShort} from './DataReelShort';
import {parseVideoInput, type VideoInput} from './video-input';

import {demoDatasets, demoPalettes} from '../../web/src/lib/public-templates';
type Selection = {template: string; style: string; title: string; accent: string; highlights: boolean};
const defaultSelection: Selection = {template: 'wind', style: 'original', title: '', accent: 'original', highlights: true};
const fontSheets = new Map<string, Promise<void>>();
const demoInputs = new Map<string, VideoInput>();

function loadFont(hash: unknown, family: string | undefined) {
  if (typeof hash !== 'string' || !/^[a-f0-9]{16}$/.test(hash) || !family) return;
  if (!fontSheets.has(hash)) fontSheets.set(hash, new Promise<void>((resolve) => {
    const sheet = document.createElement('link');
    sheet.rel = 'stylesheet';
    sheet.href = `font-${hash}.css`;
    sheet.onload = () => {void Promise.all([400, 700].map(weight => document.fonts.load(`${weight} 16px "${family}"`))).then(() => resolve(), () => resolve());};
    sheet.onerror = () => resolve();
    document.head.append(sheet);
  }));
  return fontSheets.get(hash);
}

function fitDemoTitle(title: string, video: VideoInput) {
  const visual = video.visual_spec!;
  const {typography, layout: {title_box: box}} = visual;
  const context = document.createElement('canvas').getContext('2d');
  const words = title.split(/\s+/);
  const width = box.width * video.width;
  const height = box.height * video.height;
  for (let size = typography.title_size; size >= 10; size--) {
    if (context) context.font = `${typography.title_weight} ${size}px "${typography.font_family}", sans-serif`;
    const measure = (value: string) => context?.measureText(value).width ?? value.length * size * 0.62;
    if (words.some(word => measure(word) > width)) continue;
    const lines: string[] = [];
    for (const word of words) {
      const last = lines.at(-1);
      if (last && measure(`${last} ${word}`) <= width) lines[lines.length - 1] = `${last} ${word}`;
      else lines.push(word);
    }
    const lineHeight = size * typography.title_line_height;
    const textHeight = size + Math.max(0, lines.length - 1) * lineHeight;
    if (lines.length > 2 || textHeight > height) continue;
    return {lines, font_size: size, line_height: lineHeight, first_baseline: box.y * video.height + (height - textHeight) / 2 + size};
  }
  return visual.title;
}

function DemoPlayer() {
  const [selection, setSelection] = useState(defaultSelection);
  const [input, setInput] = useState<{video: VideoInput; key: string} | null>(null);
  const [playing, setPlaying] = useState(false);
  const [failed, setFailed] = useState(false);
  const player = useRef<PlayerRef>(null);
  const scrubber = useRef<HTMLInputElement>(null);
  const elapsed = useRef<HTMLSpanElement>(null);
  const hasPlayed = useRef(false);
  const {template, style, highlights} = selection;
  useEffect(() => {
    const receive = (event: MessageEvent) => {
      if (event.origin !== location.origin || event.source !== window.parent) return;
      if (event.data?.type === 'plotize-demo-pause') player.current?.pause();
      if (event.data?.type !== 'plotize-demo-settings') return;
      const {template, style, title, accent, highlights} = event.data;
      if (!demoDatasets.some(item => item === template) || !['original', 'paper', 'ink'].includes(style) ||
          !['original', 'mint', 'gold', 'blue'].includes(accent) || typeof title !== 'string' ||
          title.length > 56 || typeof highlights !== 'boolean') return;
      setSelection({template, style, title, accent, highlights});
    };
    window.addEventListener('message', receive);
    return () => window.removeEventListener('message', receive);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false);
    const key = `${template}-${style}-${highlights ? 1 : 0}`;
    const cached = demoInputs.get(key);
    if (cached) {
      setInput({video: cached, key});
      return;
    }
    void fetch(`${key}.json`, {signal: AbortSignal.any([controller.signal, AbortSignal.timeout(10_000)])})
      .then(async response => {
        if (!response.ok) throw new Error('Missing demo');
        const {font, video} = await response.json();
        const checked = parseVideoInput(video);
        await loadFont(font, checked.visual_spec?.typography.font_family);
        if (!controller.signal.aborted) {
          demoInputs.set(key, checked);
          setInput({video: checked, key});
        }
      }).catch(() => {if (!controller.signal.aborted) setFailed(true);});
    return () => controller.abort();
  }, [template, style, highlights]);

  const video = useMemo(() => {
    if (!input) return null;
    const base = input.video;
    const visual = base.visual_spec;
    const title = selection.title.trim();
    const palette = demoPalettes[selection.accent as keyof typeof demoPalettes]?.[style === 'paper' ? 'light' : 'dark'];
    if (!visual || (!title && !palette)) return base;
    const titleLayout = title ? fitDemoTitle(title, base) : visual.title;
    return {...base, title: title || base.title, visual_spec: {
      ...visual,
      title: titleLayout,
      typography: titleLayout ? {...visual.typography, title_size: titleLayout.font_size} : visual.typography,
      series: palette ? visual.series.map((series, index) => ({...series, color: palette[index % palette.length]!})) : visual.series,
    }};
  }, [input, selection.title, selection.accent, style]);
  const playerKey = input?.key;
  useEffect(() => {
    const handle = player.current;
    if (!handle) return;
    hasPlayed.current = false;
    const start = () => {hasPlayed.current = true; setPlaying(true);};
    const stop = () => setPlaying(false);
    const updateTime = () => {
      if (!input || !scrubber.current || !elapsed.current) return;
      const current = handle.getCurrentFrame();
      const seconds = (current / input.video.fps).toFixed(1);
      scrubber.current.value = String(current);
      scrubber.current.setAttribute('aria-valuetext', `${seconds} seconds`);
      elapsed.current.textContent = `${seconds}s`;
    };
    stop();
    updateTime();
    handle.addEventListener('frameupdate', updateTime);
    handle.addEventListener('seeked', updateTime);
    handle.addEventListener('play', start);
    handle.addEventListener('pause', stop);
    handle.addEventListener('ended', stop);
    return () => {
      handle.removeEventListener('play', start);
      handle.removeEventListener('pause', stop);
      handle.removeEventListener('ended', stop);
      handle.removeEventListener('frameupdate', updateTime);
      handle.removeEventListener('seeked', updateTime);
    };
  }, [input, failed]);

  if (failed || !video) return <p role="status">{failed ? 'Preview unavailable. Choose a sample or reload to try again.' : 'Loading chart preview...'}</p>;
  const frames = Math.round(video.fps * video.duration_seconds);
  const firstHighlight = video.highlight_timeline[0];
  const initialFrame = firstHighlight
    ? Math.min(frames - 1, Math.round((firstHighlight.start_seconds + firstHighlight.end_seconds) * video.fps / 2))
    : frames - 1;
  return <>
    <Player key={playerKey} ref={player} component={DataReelShort} inputProps={video}
      durationInFrames={frames} fps={video.fps} compositionWidth={video.width} compositionHeight={video.height}
      initialFrame={initialFrame} moveToBeginningWhenEnded={false} clickToPlay={false}
      numberOfSharedAudioTags={0} style={{width: '100%', aspectRatio: `${video.width} / ${video.height}`}}
      errorFallback={() => <p role="alert">This chart preview could not play. Try a different sample.</p>} />
    <div className="playback" role="group" aria-label="Animation controls">
      <button onClick={() => {
        const handle = player.current;
        if (handle?.isPlaying()) handle.pause();
        else if (handle) {
          if (!hasPlayed.current || handle.getCurrentFrame() >= frames - 1) handle.seekTo(0);
          handle.play();
        }
      }}>{playing ? 'Pause' : 'Play'}</button>
      <button onClick={() => {player.current?.seekTo(0); player.current?.play();}}>Replay</button>
      <label className="timeline">
        <input ref={scrubber} aria-label="Animation timeline" type="range" min={0} max={frames - 1} step={1}
          defaultValue={initialFrame}
          onChange={event => {
            const next = Number(event.currentTarget.value);
            hasPlayed.current = true;
            player.current?.pause();
            player.current?.seekTo(next);
          }} />
        <span ref={elapsed} aria-hidden="true" />
      </label>
    </div>
  </>;
}

createRoot(document.getElementById('preview')!).render(<DemoPlayer />);
