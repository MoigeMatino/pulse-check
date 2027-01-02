// The logo's pulse (#216). It beats when something happens and never loops on
// its own: once when you arrive, once each time the data refreshes (so you can
// see it's live), and for as long as you're waiting on the server. With
// reduced motion asked for, the CSS keeps it still.

const WAIT_BEFORE_BUSY_MS = 250; // a quick answer shouldn't flicker

const marks = () => document.querySelectorAll(".wordmark");

/** One beat: the pulse runs along the line once. */
export function beat() {
  for (const mark of marks()) {
    if (mark.classList.contains("busy")) continue;
    mark.classList.remove("beat");
    void mark.offsetWidth; // restart the animation if it's mid-beat
    mark.classList.add("beat");
  }
}

let waiting = 0;
let timer = null;

/** Beat for as long as `promise` takes, if it takes longer than a moment. */
export async function whileWaiting(promise) {
  if (waiting++ === 0) timer = setTimeout(() => marks().forEach((m) => m.classList.add("busy")), WAIT_BEFORE_BUSY_MS);
  try {
    return await promise;
  } finally {
    if (--waiting === 0) {
      clearTimeout(timer);
      marks().forEach((m) => m.classList.remove("busy"));
    }
  }
}

document.addEventListener("animationend", (event) => {
  if (event.animationName === "logo-pulse") event.target.closest(".wordmark")?.classList.remove("beat");
});
