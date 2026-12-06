"use client";

import {type ReactNode, useEffect, useRef, useState} from "react";

type Frame = {label: string; content: ReactNode; thumbnail?: string};

export function DemoSequence({name, frames, result, auto = false}: {
  name: string;
  frames: Frame[];
  result?: ReactNode;
  auto?: boolean;
}) {
  const [index, setIndex] = useState(0);
  const [running, setRunning] = useState(false);
  const [visible, setVisible] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const interacted = useRef(false);
  useEffect(() => {
    if (!stage.current) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const observer = new IntersectionObserver(([entry]) => {
      const visible = Boolean(entry?.isIntersecting);
      setVisible(visible);
      if (auto && visible && !preference.matches && !interacted.current) {
        interacted.current = true;
        setRunning(true);
      }
    }, {threshold: 0.3});
    const respectMotion = () => { if (preference.matches) setRunning(false); };
    observer.observe(stage.current);
    preference.addEventListener("change", respectMotion);
    return () => {
      observer.disconnect();
      preference.removeEventListener("change", respectMotion);
    };
  }, [auto]);

  useEffect(() => {
    if (!running || !visible) return;
    const timer = window.setTimeout(() => {
      setIndex(index + 1);
      if (index + 1 === frames.length - 1) setRunning(false);
    }, 2700);
    return () => window.clearTimeout(timer);
  }, [index, frames.length, running, visible]);

  return <div ref={stage} className={result ? "demo-sequence demo-transformation" : "demo-sequence"} role="group" aria-label={name}>
    <div className="demo-process">
    <div className="demo-toolbar">
      <div className="demo-choices" role="group" aria-label={`${name} panels`}>
        {frames.map(({label}, step) => <button key={label} type="button" aria-pressed={index === step}
          onClick={() => {interacted.current = true; setRunning(false); setIndex(step);}}>{label}</button>)}
      </div>
      <button type="button" className="demo-replay" onClick={() => {
        interacted.current = true;
        if (index === frames.length - 1) setIndex(0);
        setRunning(!running);
      }}>{running ? "Pause sequence" : index === frames.length - 1 ? "Replay sequence" : "Play sequence"}</button>
    </div>
    <div key={index} className="demo-frame">
      {frames[index]?.content}
    </div>
    </div>
    {result && <div className="demo-result">{result}</div>}
  </div>;
}

export function DemoCompare({name, frames, initial = 0}: {name: string; frames: Frame[]; initial?: number}) {
  const [index, setIndex] = useState(initial);
  return <div className="demo-compare" role="group" aria-label={name}>
    <div className="demo-choices" role="group" aria-label={`${name} views`}>
      {frames.map(({label, thumbnail}, option) => <button key={label} type="button"
        aria-pressed={index === option} onClick={() => setIndex(option)}>
        {thumbnail && <img className="preset-thumbnail" alt="" src={thumbnail} width={100} height={54} loading="lazy" />}
        {label}
      </button>)}
    </div>
    <div key={index} className="demo-frame">
      {frames[index]?.content}
    </div>
  </div>;
}
