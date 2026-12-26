/* SolanaBench race media. The video is muted, loops and plays inline.
   Visitors who ask for reduced motion get the still poster until they press play. */
(function () {
  "use strict";
  var still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)");
  if (!still || !still.matches) return;
  var videos = document.querySelectorAll("video.race-video");
  for (var i = 0; i < videos.length; i++) {
    videos[i].autoplay = false;
    videos[i].removeAttribute("autoplay");
    videos[i].pause();
  }
})();
