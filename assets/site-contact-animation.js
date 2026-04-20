(function () {
  const pad = (value) => String(value).padStart(4, "0");
  const frameImages = Array.from(document.querySelectorAll(".contact-animation-frame"));
  if (!frameImages.length) {
    return;
  }

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  const setupFramePlayer = (frameImage) => {
    if (!(frameImage instanceof HTMLImageElement)) {
      return;
    }

    const prefix = frameImage.dataset.framePrefix;
    const frameCount = Number.parseInt(frameImage.dataset.frameCount || "", 10);
    const fps = Number.parseFloat(frameImage.dataset.frameFps || "");
    if (!prefix || !Number.isFinite(frameCount) || frameCount <= 0 || !Number.isFinite(fps) || fps <= 0) {
      return;
    }

    const sources = Array.from(
      { length: frameCount },
      (_, index) => `${prefix}${pad(index + 1)}.png`,
    );
    const finalSource = sources[sources.length - 1];

    if (prefersReducedMotion.matches) {
      frameImage.src = finalSource;
      return;
    }

    let started = false;
    let frameIndex = 0;
    let lastTimestamp = 0;
    let elapsed = 0;
    const frameDurationMs = 1000 / fps;

    const advance = (timestamp) => {
      if (!started) {
        started = true;
        lastTimestamp = timestamp;
        frameImage.src = sources[0];
        requestAnimationFrame(advance);
        return;
      }

      elapsed += timestamp - lastTimestamp;
      lastTimestamp = timestamp;

      while (elapsed >= frameDurationMs && frameIndex < sources.length - 1) {
        elapsed -= frameDurationMs;
        frameIndex += 1;
        frameImage.src = sources[frameIndex];
      }

      if (frameIndex < sources.length - 1) {
        requestAnimationFrame(advance);
      }
    };

    requestAnimationFrame(advance);
  };

  frameImages.forEach(setupFramePlayer);
})();
