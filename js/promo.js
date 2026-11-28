/* Hero promo: muted autoplay loop, sound toggle, fullscreen.
   Respects prefers-reduced-motion (poster + play, no autoplay). */
(function () {
  var root = document.getElementById("promo");
  if (!root) return;

  var video = root.querySelector(".promo-video");
  var soundBtn = root.querySelector("[data-promo-sound]");
  var fullBtn = root.querySelector("[data-promo-full]");
  var playBtn = root.querySelector("[data-promo-play]");
  if (!video || !soundBtn || !fullBtn) return;

  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var userPaused = false;

  function isMuted() {
    return video.muted || video.volume === 0;
  }

  function tryPlay() {
    var play = video.play();
    if (play && play.catch) {
      play.catch(function () {
        syncPlay();
      });
    }
  }

  function syncSound() {
    var muted = isMuted();
    soundBtn.setAttribute("aria-pressed", muted ? "false" : "true");
    soundBtn.classList.toggle("is-on", !muted);
    var label = soundBtn.querySelector("[data-sound-label]");
    if (label) label.textContent = muted ? "Sound off" : "Sound on";
    var off = soundBtn.querySelector("[data-icon-off]");
    var on = soundBtn.querySelector("[data-icon-on]");
    if (off) off.hidden = !muted;
    if (on) on.hidden = muted;
  }

  function syncPlay() {
    var paused = video.paused;
    if (playBtn) playBtn.hidden = !paused;
    root.classList.toggle("is-paused", paused);
    if (!paused) root.classList.add("is-playing");
  }

  function goFullscreen() {
    var frame = root.querySelector(".promo-frame") || root;
    var docFull = document.fullscreenElement || document.webkitFullscreenElement;
    if (docFull) {
      var exit = document.exitFullscreen || document.webkitExitFullscreen;
      if (exit) exit.call(document);
      return;
    }
    var req = frame.requestFullscreen || frame.webkitRequestFullscreen;
    if (req) {
      var result = req.call(frame);
      if (result && result.catch) {
        result.catch(function () {
          if (video.webkitEnterFullscreen) video.webkitEnterFullscreen();
        });
      }
    } else if (video.webkitEnterFullscreen) {
      video.webkitEnterFullscreen();
    }
    if (video.paused) {
      userPaused = false;
      tryPlay();
    }
  }

  if (reduceMotion) {
    video.removeAttribute("autoplay");
    video.pause();
  } else {
    video.muted = true;
    tryPlay();
  }

  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) {
            if (!video.paused) video.pause();
            return;
          }
          if (!reduceMotion && video.paused && !userPaused) {
            tryPlay();
          }
        });
      },
      { threshold: 0.35 }
    );
    io.observe(root);
  }

  soundBtn.addEventListener("click", function (event) {
    event.stopPropagation();
    video.muted = !isMuted();
    if (!video.muted && video.paused) {
      userPaused = false;
      tryPlay();
    }
    syncSound();
  });

  fullBtn.addEventListener("click", function (event) {
    event.stopPropagation();
    goFullscreen();
  });

  if (playBtn) {
    playBtn.addEventListener("click", function (event) {
      event.stopPropagation();
      userPaused = false;
      if (reduceMotion) video.muted = false;
      tryPlay();
      syncSound();
    });
  }

  video.addEventListener("click", function () {
    if (video.paused) {
      userPaused = false;
      tryPlay();
    } else {
      userPaused = true;
      video.pause();
    }
  });

  video.addEventListener("play", syncPlay);
  video.addEventListener("playing", function () {
    root.classList.add("is-playing");
    syncPlay();
  });
  video.addEventListener("pause", syncPlay);
  video.addEventListener("volumechange", syncSound);

  syncSound();
  syncPlay();
})();
