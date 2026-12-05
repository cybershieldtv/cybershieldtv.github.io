// Click-to-play YouTube player. Nothing loads from YouTube until the visitor presses play.
document.addEventListener("click", function (e) {
  var btn = e.target.closest(".yt button");
  if (!btn) return;
  var box = btn.closest(".yt");
  var id = box.getAttribute("data-yt");
  if (!/^[\w-]{11}$/.test(id)) return;
  var src = "https://www.youtube-nocookie.com/embed/" + id + "?autoplay=1&rel=0&playsinline=1";
  var list = box.getAttribute("data-list");
  if (list && /^[\w-]+$/.test(list)) src += "&list=" + list;
  var start = box.getAttribute("data-start");
  if (start && /^\d+$/.test(start)) src += "&start=" + start;
  var f = document.createElement("iframe");
  f.src = src;
  f.title = btn.getAttribute("aria-label") || "YouTube video";
  f.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share";
  f.allowFullscreen = true;
  f.referrerPolicy = "strict-origin-when-cross-origin";
  box.innerHTML = "";
  box.appendChild(f);
});
// Chapter links on a page jump the on-page player to that moment.
document.addEventListener("click", function (e) {
  var a = e.target.closest("a[data-seek]");
  if (!a) return;
  var box = document.getElementById(a.getAttribute("data-seek"));
  if (!box) return;
  e.preventDefault();
  box.setAttribute("data-start", a.getAttribute("data-t"));
  var f = box.querySelector("iframe");
  if (f) { box.innerHTML = '<button type="button" aria-label="Play"><span class="play"></span></button>'; }
  box.scrollIntoView({ behavior: "smooth", block: "center" });
  box.querySelector("button").click();
});
