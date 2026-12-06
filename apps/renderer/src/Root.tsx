import type {FC} from 'react';
import {AbsoluteFill, Composition, useVideoConfig, type CalculateMetadataFunction} from 'remotion';
import sampleVideoInput from '../examples/video-input.json';
import {DataReelShort} from './DataReelShort';
import {parseVideoInput, type VideoInput} from './video-input';

const defaultProps = parseVideoInput(sampleVideoInput);

const calculateVideoMetadata: CalculateMetadataFunction<VideoInput> = ({props}) => {
  const videoInput = parseVideoInput(props);

  return {
    durationInFrames: Math.round(videoInput.fps * videoInput.duration_seconds),
    fps: videoInput.fps,
    height: videoInput.height,
    width: videoInput.width,
  };
};

const PlotizeWatermark: FC = () => {
  const {width, height} = useVideoConfig();
  const size = Math.max(12, Math.round(Math.min(width, height) * 0.022));
  return <div style={{
    position: 'absolute', right: size, bottom: size, padding: '0.36em 0.62em',
    display: 'flex', alignItems: 'center', gap: '0.42em', background: '#141d22',
    color: '#fff', border: '1px solid #ffffff66', borderRadius: 6,
    font: `700 ${size}px Arial, sans-serif`,
  }}>
    <svg aria-hidden="true" width="1em" height="1em" viewBox="0 0 24 24">
      <path d="M3 19 9 12 14 15 21 5 M16 5h5v5"
        fill="none" stroke="#9fe8d9" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
    Plotize
  </div>;
};

const HostedFree: FC<VideoInput> = (props) => <AbsoluteFill>
  <DataReelShort {...props} />
  <PlotizeWatermark />
</AbsoluteFill>;

export const Root: FC = () => {
  return (
    <>
      {['PlotizeShort', 'DataReelShort'].map((id) => <Composition
        key={id}
        calculateMetadata={calculateVideoMetadata}
        component={DataReelShort}
        defaultProps={defaultProps}
        id={id}
      />)}
      <Composition id="PlotizeHostedFree" component={HostedFree}
        defaultProps={defaultProps} calculateMetadata={calculateVideoMetadata}
        durationInFrames={1} fps={30} width={1080} height={1920} />
    </>
  );
};
