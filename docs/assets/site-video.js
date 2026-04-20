(function () {
  const SEEK_SECONDS = 5;
  const siteVideos = Array.from(document.querySelectorAll(".site-video-player"));
  if (!siteVideos.length) {
    return;
  }

  let activeVideo = null;

  const selectActiveVideo = (candidate) => {
    if (candidate instanceof HTMLVideoElement) {
      activeVideo = candidate;
      return;
    }
    const playingVideo = siteVideos.find((video) => !video.paused);
    activeVideo = playingVideo || siteVideos[0] || null;
  };

  siteVideos.forEach((video) => {
    video.addEventListener("pointerdown", () => selectActiveVideo(video));
    video.addEventListener("focus", () => selectActiveVideo(video));
    video.addEventListener("play", () => selectActiveVideo(video));
  });
  selectActiveVideo(document.activeElement);

  document.addEventListener("keydown", (event) => {
    const target = event.target;
    const typingTarget = target instanceof HTMLElement && (
      target.isContentEditable ||
      /^(INPUT|TEXTAREA|SELECT|BUTTON)$/.test(target.tagName)
    );
    if (typingTarget || !activeVideo) {
      return;
    }

    if (event.key === "ArrowLeft") {
      event.preventDefault();
      activeVideo.currentTime = Math.max(activeVideo.currentTime - SEEK_SECONDS, 0);
      return;
    }

    if (event.key === "ArrowRight") {
      event.preventDefault();
      const duration = Number.isFinite(activeVideo.duration)
        ? activeVideo.duration
        : activeVideo.currentTime;
      activeVideo.currentTime = Math.min(activeVideo.currentTime + SEEK_SECONDS, duration);
    }
  });
})();
