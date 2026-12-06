"use client";

import {useState} from "react";
import {creatorReels, featuredReel as featured, marketingAssets} from "@/lib/marketing-assets";
import {ChartShowcase} from "./ChartShowcase";

type ReelId = typeof creatorReels[number];

export function CreatorReels() {
  const [selected, setSelected] = useState<ReelId>(featured);
  const [playing, setPlaying] = useState<ReelId>(featured);
  return <section className="creator-reels" aria-label="Video showcases">
    <div className="reel-stage">
      {creatorReels.map(id => <figure key={id} id={id} className="creator-reel"
        data-featured={id === featured} data-selected={id === selected}>
        <ChartShowcase id={id} reel autoPlay={id === featured}
          playingAllowed={id === playing} onPlay={() => setPlaying(id)} />
        <figcaption>{marketingAssets[id].category}</figcaption>
      </figure>)}
    </div>
    <div className="reel-picker" role="group" aria-label="Choose a video">
      {creatorReels.map(id => <button key={id} type="button" aria-controls={id}
        aria-pressed={id === selected} onClick={() => {setSelected(id); setPlaying(id);}}>{marketingAssets[id].category}</button>)}
    </div>
    <p className="reel-note">{marketingAssets[selected].attribution ?? (
      marketingAssets[selected].dataset === "gpt5-market"
        ? "Made in Plotize with historical market data."
        : "Made in Plotize with illustrative data."
    )}</p>
  </section>;
}
