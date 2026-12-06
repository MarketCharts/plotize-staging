"use client";

import {useEffect, useRef, useState} from "react";
import {marketingAssets, type MarketingAssetId} from "@/lib/marketing-assets";

export function ChartShowcase({
  id, reel = false, autoPlay = false, playingAllowed = true, onPlay,
}: {
  id: MarketingAssetId;
  reel?: boolean;
  autoPlay?: boolean;
  playingAllowed?: boolean;
  onPlay?: () => void;
}) {
  const {title, poster, video, width, height} = marketingAssets[id];
  const frame = useRef<HTMLDivElement>(null);
  const player = useRef<HTMLVideoElement>(null);
  const attemptedAutoplay = useRef(false);
  const [failed, setFailed] = useState(false);
  const [posterFailed, setPosterFailed] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [loadVideo, setLoadVideo] = useState(false);
  useEffect(() => {
    if (!playingAllowed) player.current?.pause();
  }, [playingAllowed]);
  useEffect(() => {
    if (!frame.current) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const desktop = window.matchMedia("(min-width: 900px)");
    const connection = (navigator as Navigator & {connection?: {saveData?: boolean}}).connection;
    let visible = false;
    const update = () => {
      if (!visible || document.hidden) {
        player.current?.pause();
      } else if (autoPlay && playingAllowed && desktop.matches && !preference.matches
          && !attemptedAutoplay.current && !connection?.saveData) {
        attemptedAutoplay.current = true;
        setLoadVideo(true);
      }
    };
    const observer = new IntersectionObserver(([entry]) => {
      visible = entry.intersectionRatio >= (autoPlay && !attemptedAutoplay.current ? 0.6 : 0.1);
      update();
    }, {threshold: [0.1, 0.6]});
    const motionChanged = () => {if (autoPlay && preference.matches) player.current?.pause(); else update();};
    observer.observe(frame.current);
    preference.addEventListener("change", motionChanged);
    desktop.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      observer.disconnect();
      preference.removeEventListener("change", motionChanged);
      desktop.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, [autoPlay, playingAllowed]);
  useEffect(() => {
    if (loadVideo) void player.current?.play().catch(() => {});
  }, [loadVideo]);

  return <div ref={frame} className={reel ? "showcase-media showcase-reel" : "showcase-media"} style={{aspectRatio: width / height}}>
    {!posterFailed && <img className="showcase-poster" src={poster} alt={title}
      width={width} height={height} loading={autoPlay && reel ? "eager" : "lazy"}
      fetchPriority={autoPlay && reel ? "high" : "low"} onError={() => setPosterFailed(true)} />}
    {posterFailed && !loadVideo && <span className="showcase-placeholder">{title}</span>}
    {video && loadVideo && !failed && <video ref={player} src={video} poster={poster}
      muted playsInline loop={reel} controls={!reel} preload="none" aria-label={title}
      onPlay={() => {setPlaying(true); onPlay?.();}} onPause={() => setPlaying(false)}
      onError={() => {setFailed(true); setPlaying(false);}} />}
    {failed ? <span className="showcase-fallback">Video unavailable</span> : video && (reel || !loadVideo) &&
      <button type="button" className="showcase-play" aria-label={`${playing ? "Pause" : "Play"} ${title}`}
        title={reel ? (playing ? "Pause" : "Play") : undefined}
        onClick={() => {
          if (playing) player.current?.pause();
          else if (loadVideo) void player.current?.play().catch(() => {});
          else setLoadVideo(true);
        }}><span aria-hidden="true">{playing ? "\u23f8" : "\u25b6"}</span>{!reel && <span>Play</span>}</button>}
  </div>;
}
