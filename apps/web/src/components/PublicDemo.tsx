"use client";

import Link from "next/link";
import {useEffect, useRef, useState} from "react";
import {demoPalettes, demoAccents, demoDatasets, demoStyles, demoStyleSamples, demoTitleLimit, publicTemplates, saveDemoDraft, templateHref, type DemoDraft} from "@/lib/public-templates";
import {marketingCopy} from "@/lib/marketing";

function StyleSample({style}: {style: DemoDraft["style"]}) {
  const {background, ink, colors} = demoStyleSamples[style];
  return <span className="style-sample" aria-hidden="true" style={{background, color: ink}}>
    <span>Aa</span>
    <svg viewBox="0 0 74 28" fill="none" strokeWidth="2" preserveAspectRatio="none">
      <path d="M1 22 17 20 31 11 46 15 73 4" stroke={colors[0]} />
      <path d="M1 13 20 16 31 21 49 12 73 15" stroke={colors[1]} />
      <path d="M1 26 15 26 38 22 55 25 73 19" stroke={colors[2]} />
    </svg>
  </span>;
}

export function PublicDemo() {
  const [draft, setDraft] = useState<DemoDraft>({template: "wind", style: "original", accent: "original", title: "", highlights: true});
  const [loaded, setLoaded] = useState(false);
  const frame = useRef<HTMLIFrameElement>(null);
  const stage = useRef<HTMLDivElement>(null);
  const titleInput = useRef<HTMLInputElement>(null);
  const draftIntent = useRef<string>(null);

  useEffect(() => {
    if (!stage.current) return;
    const openFromLink = () => {if (location.hash === "#demo") setLoaded(true);};
    openFromLink();
    window.addEventListener("hashchange", openFromLink);
    const visibility = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setLoaded(true);
      else frame.current?.contentWindow?.postMessage({type: "plotize-demo-pause"}, location.origin);
    }, {rootMargin: "0px", threshold: 0.1});
    visibility.observe(stage.current);
    const pauseOnHide = () => {
      if (document.hidden) frame.current?.contentWindow?.postMessage({type: "plotize-demo-pause"}, location.origin);
    };
    document.addEventListener("visibilitychange", pauseOnHide);
    return () => {
      visibility.disconnect();
      window.removeEventListener("hashchange", openFromLink);
      document.removeEventListener("visibilitychange", pauseOnHide);
    };
  }, []);

  function sync() {frame.current?.contentWindow?.postMessage({type: "plotize-demo-settings", ...draft}, location.origin);}
  useEffect(sync, [draft]);

  const sample = publicTemplates[draft.template];
  const customized = draft.template !== demoDatasets[0] || draft.style !== "original"
    || draft.accent !== "original" || Boolean(draft.title.trim()) || !draft.highlights;
  return <section id="demo" className="marketing-band interactive-product" aria-labelledby="demo-title" tabIndex={-1}>
    <div className="marketing-shell interactive-shell">
      <p className="eyebrow">Try Plotize</p>
      <h2 id="demo-title">Make the story yours.</h2>
      <p>Pick a story and make it yours. No account needed.</p>
      <div className="interactive-demo">
        <div id="demo-preview" className="interactive-stage" ref={stage}>
          {loaded ? <iframe ref={frame} title="Live chart animation preview" src="/demo/index.html" onLoad={sync} />
            : <img src={sample.poster} alt={sample.title} width={480} height={854} loading="lazy" />}
        </div>
        <div className="interactive-controls">
          <fieldset><legend>Sample dataset</legend><div className="dataset-options">
            {demoDatasets.map(template => <button key={template} type="button" aria-pressed={draft.template === template}
              data-funnel-event="demo_interacted" data-demo-control="dataset"
              onClick={() => {setLoaded(true); setDraft({...draft, template, title: ""});}}>
              <img src={publicTemplates[template].poster} width={480} height={854} alt="" loading="lazy" />
              <span>{publicTemplates[template].title}</span>
            </button>)}
          </div></fieldset>
          <label>Video title<input ref={titleInput} value={draft.title} placeholder={sample.title} maxLength={demoTitleLimit}
            onChange={event => setDraft({...draft, title: event.target.value.replace(/[\p{C}\p{Zl}\p{Zp}]/gu, "")})} /></label>
          <fieldset><legend>Style</legend><div className="style-options">
            {(Object.keys(demoStyles) as DemoDraft["style"][]).map(style => <button key={style} type="button"
              data-funnel-event="demo_interacted" data-demo-control="style"
              aria-pressed={draft.style === style} onClick={() => {setLoaded(true); setDraft({...draft, style});}}>
              <StyleSample style={style} />{demoStyles[style]}</button>)}
          </div></fieldset>
          <fieldset><legend>Series palette</legend><div className="demo-swatches">
            {Object.entries(demoAccents).map(([accent, label]) => <button key={accent} type="button" title={label}
              aria-label={label} aria-pressed={draft.accent === accent} onClick={() => setDraft({...draft, accent: accent as DemoDraft["accent"]})}>
              {accent === "original" ? label : <>
                <span className="palette-sample" aria-hidden="true">{demoPalettes[accent as keyof typeof demoPalettes].dark.map(color =>
                  <i key={color} style={{backgroundColor: color}} />)}</span>{label}
              </>}
            </button>)}
          </div></fieldset>
          <label className="demo-highlight-toggle"><input type="checkbox" checked={draft.highlights}
            onChange={event => setDraft({...draft, highlights: event.target.checked})} /> Show prepared highlights</label>
          <p className="demo-credit">{draft.template === "gpt5-market" ? "Historical Polymarket odds with sourced release milestones." : "Illustrative data and a prepared manual highlight."}</p>
          <div className="demo-conversion">
            {customized ? <button type="button" className="primary-action" onClick={() => {
              const intent = draftIntent.current ??= crypto.randomUUID();
              saveDemoDraft(intent, draft);
              window.location.assign(templateHref(draft.template, intent));
            }}>Continue editing your video</button>
              : <button type="button" className="primary-action" onClick={() => {setLoaded(true); titleInput.current?.focus();}}>Try it yourself</button>}
            <Link href={marketingCopy.startHref} prefetch={false} className="text-link">Create a video with your own data</Link>
          </div>
          {customized && <div className="demo-draft-note">
            <p className="demo-credit">Keep this design when you continue in the editor.</p>
            <a className="text-link" href="#demo-preview">Back to preview</a>
          </div>}
        </div>
      </div>
    </div>
  </section>;
}
