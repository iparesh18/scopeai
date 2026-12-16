import { useEffect, useState } from "react";

const STAGE_MS = 3800; // Timed mode: how long each stage message stays before the next one

// The "AI is working" panel: a drifting orb, a shimmering headline, the current
// stage message, little stage bars, and a live seconds counter.
//
// Two modes:
//   - Live (task.live = true, used by /plan and /documents): the server streams
//     { stage, message } updates, so the bars and message show what is REALLY
//     happening, e.g. "Estimating hours for 5 features…".
//   - Timed (brief analysis): no stream, so the stages simply advance every few
//     seconds and stop on the last one, so a long wait never looks frozen.
export default function BusyBanner({ title, stages, live = false, progress = null }) {
  const [seconds, setSeconds] = useState(0);
  const [timedIndex, setTimedIndex] = useState(0);

  useEffect(() => {
    const timer = setInterval(() => setSeconds((value) => value + 1), 1000);
    return () => clearInterval(timer);
  }, []);

  useEffect(() => {
    if (live) return undefined; // Live mode moves only when the server says so
    const timer = setInterval(() => {
      setTimedIndex((index) => Math.min(index + 1, stages.length - 1)); // Stay on the last stage
    }, STAGE_MS);
    return () => clearInterval(timer);
  }, [stages, live]);

  let stageIndex = timedIndex;
  let message = stages[timedIndex].label;
  if (live) {
    const liveIndex = progress ? stages.findIndex((stage) => stage.id === progress.stage) : -1;
    stageIndex = Math.max(liveIndex, 0); // Before the first update, show the first stage
    message = progress ? progress.message : stages[0].label;
  }

  return (
    <div className="busy" role="status" aria-live="polite">
      <div className="orb" aria-hidden="true">
        <span className="orb-blob orb-blob-a" />
        <span className="orb-blob orb-blob-b" />
        <span className="orb-blob orb-blob-c" />
      </div>

      <div className="busy-text">
        <p className="busy-title shimmer">{title}</p>
        {/* key={message} remounts the line, so each new message plays its fade-in */}
        <p key={message} className="busy-stage">
          {message}
        </p>
        <div className="busy-bars" aria-hidden="true">
          {stages.map((stage, index) => (
            <span key={stage.id} className={index <= stageIndex ? "busy-bar is-on" : "busy-bar"} />
          ))}
        </div>
      </div>

      <span className="busy-time mono" aria-label={`${seconds} seconds`}>
        {String(seconds).padStart(2, "0")}s
      </span>
    </div>
  );
}
